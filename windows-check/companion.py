import json
import os
import platform
import socket
import socketserver
import sys
import tempfile
import threading
import time
import uuid

import pmd
import sharepin_protocol as wire

APP_FOLDER_NAME = "Location Changer GPS"
IOS_BUNDLE_ID = "com.eclipticaapp.FakeLocationChanger"
PAIRING_CODE_LIFETIME = 180
PAIRING_ATTEMPTS = 3


def support_folder():
    if os.name == "nt":
        root = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        root = os.path.expanduser("~/Library/Application Support")
    else:
        root = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    folder = os.path.join(root, APP_FOLDER_NAME)
    os.makedirs(folder, exist_ok=True)
    return folder


def computer_name():
    return platform.node().replace(".local", "") or "PC"


class PeerStore:
    def __init__(self, path=None):
        self.path = path or os.path.join(support_folder(), "peers.json")
        self.lock = threading.Lock()

    def read(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return {}

    def write(self, peers):
        temporary = self.path + ".new"
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(wire.encode_json(peers).decode("utf-8"))
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def secret(self, peer_id):
        entry = self.read().get(peer_id)
        if not entry:
            return None
        return wire.from_base64(entry["secret"])

    def add(self, peer_id, name, secret, paired_at=None):
        with self.lock:
            peers = self.read()
            peers[peer_id] = {
                "id": peer_id,
                "name": name,
                "secret": wire.to_base64(secret),
                "pairedAt": wire.seconds(time.time() if paired_at is None else paired_at),
            }
            self.write(peers)
        return True

    def forget(self, peer_id):
        with self.lock:
            peers = self.read()
            peers.pop(peer_id, None)
            self.write(peers)
        return True

    def all(self):
        return sorted(self.read().values(), key=lambda entry: entry["pairedAt"])


class PairingCode:
    def __init__(self, value=None, created_at=None):
        self.value = value or wire.make_pairing_code()
        self.created_at = time.time() if created_at is None else created_at
        self.attempts = 0
        self.used = False
        self.lock = threading.Lock()

    def check(self, candidate, now=None):
        now = time.time() if now is None else now
        with self.lock:
            if self.used:
                return "alreadyUsed", 0
            if now - self.created_at > PAIRING_CODE_LIFETIME:
                return "expired", 0
            if self.attempts >= PAIRING_ATTEMPTS:
                return "exhausted", 0
            if candidate != self.value:
                self.attempts += 1
                left = PAIRING_ATTEMPTS - self.attempts
                return ("wrong", left) if left > 0 else ("exhausted", 0)
            self.used = True
            return "accepted", 0

    @property
    def spent(self):
        with self.lock:
            return self.used or self.attempts >= PAIRING_ATTEMPTS


class LocationDaemon:
    def __init__(self, log):
        self.log = log
        self.lock = threading.Lock()
        self.activity = "idle"
        self.detail = None
        self.device_name = None
        self.target = None
        self.generation = 0
        self.worker = None
        self.stopping = threading.Event()

    def status(self):
        with self.lock:
            target = self.target
            return wire.status_response(
                self.activity,
                device_name=self.device_name,
                latitude=target[0] if target else None,
                longitude=target[1] if target else None,
                detail=self.detail,
            )

    def set_location(self, latitude, longitude):
        with self.lock:
            self.target = (latitude, longitude)
            self.generation += 1
            if self.activity == "idle":
                self.activity = "connecting"
        self.ensure_worker()

    def clear_location(self):
        with self.lock:
            self.target = None
            self.generation += 1
            self.activity = "idle"
            self.detail = None

    def shutdown(self):
        self.stopping.set()
        self.clear_location()
        worker = self.worker
        if worker:
            worker.join(timeout=10)

    def ensure_worker(self):
        if self.worker and self.worker.is_alive():
            return
        self.worker = threading.Thread(target=self.hold, daemon=True)
        self.worker.start()

    def note(self, activity, detail=None):
        with self.lock:
            self.activity = activity
            self.detail = detail
        if detail:
            self.log(activity + ": " + detail)
        else:
            self.log(activity)

    def wanted(self):
        with self.lock:
            return self.target, self.generation

    def hold(self):
        while not self.stopping.is_set():
            target, generation = self.wanted()
            if target is None:
                return

            found = pmd.devices()
            if not found:
                self.note("connecting", "no iPhone is reachable")
                if self.wait(4, generation):
                    continue
                return

            device = found[0]
            with self.lock:
                self.device_name = device["name"]

            self.note("connecting", "opening the tunnel")
            tunnel, transcript = pmd.open_tunnel(device["udid"], log=lambda line: None)
            if tunnel is None:
                trouble = pmd.diagnose(transcript)
                if trouble == "deviceLocked":
                    self.note("deviceLocked", "unlock the iPhone")
                elif trouble == "needsElevation":
                    self.note("retrying", "this PC refused the tunnel without admin rights")
                elif trouble == "developerModeOff":
                    self.note("retrying", "Developer Mode is off on the iPhone")
                else:
                    self.note("retrying", "the tunnel did not open")
                if self.wait(6, generation):
                    continue
                return

            try:
                self.ride(tunnel)
            finally:
                tunnel.stop()

    def ride(self, tunnel):
        mover = None
        held = None
        while not self.stopping.is_set():
            target, _ = self.wanted()
            if target is None:
                if mover:
                    mover.kill()
                if held is not None:
                    pmd.clear_location(tunnel.endpoint)
                return

            if mover is None or mover.poll() is not None or held != target:
                if mover:
                    mover.kill()
                mover = pmd.start_location(tunnel.endpoint, target[0], target[1])
                held = target
                self.note("holding")

            if not tunnel.alive:
                self.note("retrying", "the tunnel closed")
                if mover:
                    mover.kill()
                return

            time.sleep(1)

        if mover:
            mover.kill()

    def wait(self, seconds, generation):
        finish = time.time() + seconds
        while time.time() < finish:
            if self.stopping.is_set():
                return False
            target, current = self.wanted()
            if target is None:
                return False
            if current != generation:
                return True
            time.sleep(0.25)
        return True


class ControlCenter:
    def __init__(self, store, daemon, log):
        self.store = store
        self.daemon = daemon
        self.log = log
        self.replay = wire.ReplayCache()
        self.lock = threading.Lock()
        self.active_code = None

    def begin_pairing(self, code=None):
        with self.lock:
            self.active_code = code or PairingCode()
            return self.active_code

    def end_pairing(self):
        with self.lock:
            self.active_code = None

    def handle(self, name, payload):
        if name == "pair":
            return self.pair(payload)
        if name == "command":
            return self.command(payload)
        return self.reject("unexpected frame")

    def pair(self, request):
        with self.lock:
            code = self.active_code
        if code is None:
            return self.reject("this computer is not waiting to pair")

        outcome, left = code.check(request.get("code", ""))
        if outcome == "accepted":
            secret = wire.make_secret()
            peer_id = request.get("peerID") or str(uuid.uuid4()).upper()
            self.store.add(peer_id, request.get("peerName", "iPhone"), secret)
            self.end_pairing()
            self.log("paired with " + request.get("peerName", "iPhone"))
            return wire.paired_response(peer_id, secret)
        if outcome == "wrong":
            return self.reject("wrong code, %d attempts left" % left)
        self.end_pairing()
        if outcome == "expired":
            return self.reject("the code expired")
        if outcome == "alreadyUsed":
            return self.reject("that code was already used")
        return self.reject("too many wrong codes")

    def command(self, envelope):
        secret = self.store.secret(envelope.get("peerID", ""))
        rejection = wire.verify(envelope, secret, self.replay)
        if rejection:
            return self.reject(
                {
                    "unknownPeer": "this device is not paired with this computer",
                    "badSignature": "the command was not signed by a paired device",
                    "staleTimestamp": "the command is too old",
                    "replayed": "the command was already used",
                }[rejection]
            )

        name, values = wire.read_command(wire.from_base64(envelope["body"]))
        if name == "status":
            return self.daemon.status()
        if name == "setLocation":
            latitude, longitude = values
            if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
                return self.reject("those coordinates are not on Earth")
            self.daemon.set_location(latitude, longitude)
            return self.daemon.status()
        if name == "clearLocation":
            self.daemon.clear_location()
            return self.daemon.status()
        return self.reject("the command could not be read")

    def reject(self, reason):
        self.log("refused: " + reason)
        return wire.failure_response(reason)


class FrameHandler(socketserver.BaseRequestHandler):
    def handle(self):
        buffer = b""
        self.request.settimeout(300)
        while True:
            try:
                chunk = self.request.recv(64 * 1024)
            except (socket.timeout, OSError):
                return
            if not chunk:
                return
            buffer += chunk
            if len(buffer) > 256 * 1024:
                return
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                self.respond(line)

    def respond(self, line):
        if not line.strip():
            return
        try:
            name, payload = wire.read_frame(line)
            response = self.server.center.handle(name, payload)
        except Exception:
            response = wire.failure_response("the frame could not be read")
        try:
            self.request.sendall(wire.frame_line(wire.response_frame(response)))
        except OSError:
            pass


class ControlServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, center):
        self.center = center
        super().__init__(("0.0.0.0", 0), FrameHandler)


def local_address():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 80))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def advertise(port, log):
    try:
        from zeroconf import ServiceInfo, Zeroconf
    except ImportError:
        log("zeroconf is missing, the iPhone will not find this computer")
        return None, None

    address = local_address()
    name = computer_name()
    info = ServiceInfo(
        wire.BONJOUR_TYPE + ".local.",
        name + "." + wire.BONJOUR_TYPE + ".local.",
        addresses=[socket.inet_aton(address)],
        port=port,
        properties={},
        server=name.replace(" ", "-") + ".local.",
    )
    zeroconf = Zeroconf()
    zeroconf.register_service(info)
    log("announced as " + name + " at " + address + ":" + str(port))
    return zeroconf, info


def host_id():
    path = os.path.join(support_folder(), "host-id.txt")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = handle.read().strip()
            if value:
                return value
    except OSError:
        pass
    value = str(uuid.uuid4()).upper()
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(value)
    except OSError:
        pass
    return value


def pair_over_cable(store, log):
    found = pmd.devices()
    if not found:
        log("no iPhone on the cable")
        return False
    device = found[0]
    identity = wire.provisioned_identity(
        host_id(), computer_name(), str(uuid.uuid4()).upper(), wire.make_secret()
    )
    staging = tempfile.mkdtemp()
    local = os.path.join(staging, wire.IDENTITY_FILE_NAME)
    with open(local, "wb") as handle:
        handle.write(wire.encode_json(identity))

    code, output = pmd.push_identity(IOS_BUNDLE_ID, device["udid"], local)
    try:
        os.remove(local)
        os.rmdir(staging)
    except OSError:
        pass

    if code != 0:
        log("the pairing file could not be delivered")
        log(output.strip()[-400:])
        return False

    store.add(identity["peerID"], device["name"], wire.from_base64(identity["secret"]))
    log("paired with " + device["name"] + " over the cable")
    return True


def log_line(text):
    print(time.strftime("%H:%M:%S") + "  " + text, flush=True)


def run_server():
    store = PeerStore()
    daemon = LocationDaemon(log_line)
    center = ControlCenter(store, daemon, log_line)
    server = ControlServer(center)
    port = server.server_address[1]
    zeroconf, info = advertise(port, log_line)

    known = store.all()
    log_line("paired iPhones: " + (", ".join(peer["name"] for peer in known) or "none yet"))
    log_line("waiting for the iPhone")

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log_line("stopping")
    finally:
        daemon.shutdown()
        server.shutdown()
        if zeroconf and info:
            zeroconf.unregister_service(info)
            zeroconf.close()
    return 0


def main(argv):
    wire.use_utf8_output()
    if argv and argv[0] == "pair":
        return 0 if pair_over_cable(PeerStore(), log_line) else 1
    if argv and argv[0] == "devices":
        for device in pmd.devices():
            log_line("%(name)s  %(model)s  iOS %(version)s  %(link)s" % device)
        return 0
    if argv and argv[0] == "peers":
        for peer in PeerStore().all():
            log_line(peer["name"] + "  " + peer["id"])
        return 0
    return run_server()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--pmd":
        sys.argv = ["pymobiledevice3"] + sys.argv[2:]
        from pymobiledevice3.__main__ import main as pmd_main

        sys.exit(pmd_main())
    sys.exit(main(sys.argv[1:]))
