import json
import os
import subprocess
import sys
import threading
import time

CREATE_NO_WINDOW = 0x08000000


def hidden():
    if os.name != "nt":
        return {}
    return {"creationflags": CREATE_NO_WINDOW}


def command(args):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--pmd"] + list(args)
    return [sys.executable, "-m", "pymobiledevice3"] + list(args)


def run(args, timeout=30):
    try:
        done = subprocess.run(
            command(args),
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            **hidden()
        )
    except subprocess.TimeoutExpired:
        return 124, "the command ran out of time"
    except OSError as problem:
        return 125, str(problem)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def start(args):
    return subprocess.Popen(
        command(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        encoding="utf-8",
        errors="replace",
        **hidden()
    )


def json_array(text):
    start_at = text.find("[")
    end_at = text.rfind("]")
    if start_at < 0 or end_at < 0:
        return None
    try:
        return json.loads(text[start_at : end_at + 1])
    except ValueError:
        return None


def json_value(text):
    for opener, closer in (("{", "}"), ("[", "]")):
        start_at = text.find(opener)
        end_at = text.rfind(closer)
        if start_at < 0 or end_at < start_at:
            continue
        try:
            return json.loads(text[start_at : end_at + 1])
        except ValueError:
            continue
    return None


def listed_entries(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        gathered = []
        for part in value.values():
            if isinstance(part, list):
                gathered.extend(part)
        return gathered
    return []


def first_of(entry, keys, fallback=""):
    for key in keys:
        found = entry.get(key)
        if found:
            return found
    return fallback


BROWSE_REST = 20.0
_browsed = {"at": 0.0, "found": []}


def browsed_devices():
    now = time.monotonic()
    if _browsed["at"] and now - _browsed["at"] < BROWSE_REST:
        return _browsed["found"]
    code, output = run(["remote", "browse", "--timeout", "1"], timeout=15)
    _browsed["at"] = time.monotonic()
    entries = listed_entries(json_value(output)) if code == 0 else []
    if not entries:
        _browsed["found"] = []
        return []
    found = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        udid = first_of(entry, ("udid", "identifier", "UniqueDeviceID"))
        model = first_of(entry, ("model", "product_type", "ProductType"), "unknown")
        if not udid:
            continue
        if model != "unknown" and not model.startswith(("iPhone", "iPad")):
            continue
        found[udid] = {
            "udid": udid,
            "name": first_of(entry, ("name", "DeviceName"), "iPhone"),
            "model": model,
            "version": "unknown",
            "link": "tunnel",
        }
    _browsed["found"] = list(found.values())
    return _browsed["found"]


def devices():
    cabled = usbmux_devices()
    if cabled:
        return cabled
    return browsed_devices()


def usbmux_devices():
    code, output = run(["usbmux", "list"])
    if code != 0:
        return []
    entries = json_array(output)
    if entries is None:
        return []
    found = {}
    for entry in entries:
        udid = entry.get("UniqueDeviceID") or entry.get("Identifier")
        if not udid:
            continue
        device = {
            "udid": udid,
            "name": entry.get("DeviceName", "iPhone"),
            "model": entry.get("ProductType", "unknown"),
            "version": entry.get("ProductVersion", "unknown"),
            "link": entry.get("ConnectionType", "unknown"),
        }
        if udid not in found or device["link"] == "USB":
            found[udid] = device
    return list(found.values())


def rsd_endpoint(text):
    for line in text.splitlines():
        fields = line.split()
        if "--rsd" in fields:
            spot = fields.index("--rsd")
            if len(fields) > spot + 2 and fields[spot + 2].isdigit():
                return fields[spot + 1], int(fields[spot + 2])
    host = None
    port = None
    for line in text.splitlines():
        line = line.strip()
        if "RSD Address:" in line:
            host = line.split("RSD Address:", 1)[1].strip()
        elif "RSD Port:" in line:
            tail = line.split("RSD Port:", 1)[1].strip()
            if tail.isdigit():
                port = int(tail)
    if host and port:
        return host, port
    return None


def diagnose(text):
    lowered = text.lower()
    if "has not been unlocked recently" in lowered:
        return "deviceLocked"
    if "requires root privileges" in lowered or "administrator" in lowered:
        return "needsElevation"
    if "developer mode" in lowered:
        return "developerModeOff"
    return None


class Tunnel:
    def __init__(self, process, endpoint, transcript):
        self.process = process
        self.endpoint = endpoint
        self.transcript = transcript

    @property
    def alive(self):
        return self.process.poll() is None

    def stop(self):
        try:
            self.process.kill()
        except Exception:
            pass


def open_tunnel(udid, timeout=45, log=None):
    process = start(["remote", "start-tunnel", "--native", "--udid", udid])
    lines = []
    endpoint = None
    killer = threading.Timer(timeout, process.kill)
    killer.start()
    try:
        while True:
            line = process.stdout.readline()
            if not line:
                break
            line = line.rstrip()
            lines.append(line)
            if log:
                log(line)
            endpoint = rsd_endpoint("\n".join(lines))
            if endpoint:
                break
    finally:
        killer.cancel()
    transcript = "\n".join(lines)
    if endpoint is None:
        try:
            process.kill()
        except Exception:
            pass
        return None, transcript
    return Tunnel(process, endpoint, transcript), transcript


def start_location(endpoint, latitude, longitude):
    return start(
        [
            "developer",
            "dvt",
            "simulate-location",
            "set",
            "--rsd",
            endpoint[0],
            str(endpoint[1]),
            "--",
            repr(latitude),
            repr(longitude),
        ]
    )


def clear_location(endpoint):
    return run(
        [
            "developer",
            "dvt",
            "simulate-location",
            "clear",
            "--rsd",
            endpoint[0],
            str(endpoint[1]),
        ],
        timeout=20,
    )


def push_identity(bundle_id, udid, local_path):
    return run(
        [
            "apps",
            "push",
            "--udid",
            udid,
            "--documents",
            bundle_id,
            local_path,
            "Documents/sharepin-pairing.json",
        ],
        timeout=60,
    )
