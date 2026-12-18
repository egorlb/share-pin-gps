import json
import os
import socket
import tempfile
import threading
import time

import companion
import sharepin_protocol as wire

failures = []


def check(name, condition, detail=""):
    if condition:
        print("  ok    " + name)
    else:
        print("  FAIL  " + name + ("  " + detail if detail else ""))
        failures.append(name)


class Caller:
    def __init__(self, port):
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.buffer = b""

    def ask(self, frame):
        self.socket.sendall(wire.frame_line(frame))
        while b"\n" not in self.buffer:
            chunk = self.socket.recv(65536)
            if not chunk:
                raise OSError("the server hung up")
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        name, payload = wire.read_frame(line)
        return payload

    def close(self):
        self.socket.close()


def main():
    wire.use_utf8_output()
    folder = tempfile.mkdtemp()
    store = companion.PeerStore(os.path.join(folder, "peers.json"))
    daemon = companion.LocationDaemon(lambda text: None)
    center = companion.ControlCenter(store, daemon, lambda text: None)
    server = companion.ControlServer(center)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    print("protocol")
    check("samples match Swift", wire.self_check() == 0)

    print("pairing")
    caller = Caller(port)
    answer = caller.ask({"pair": {"_0": {"peerID": "P1", "peerName": "iPhone", "code": "000000"}}})
    check("refuses when not pairing", "failure" in answer, json.dumps(answer))

    code = center.begin_pairing(companion.PairingCode("424242"))
    answer = caller.ask({"pair": {"_0": {"peerID": "P1", "peerName": "iPhone", "code": "111111"}}})
    check("refuses a wrong code", "failure" in answer and "2 attempts left" in answer["failure"]["reason"])

    answer = caller.ask({"pair": {"_0": {"peerID": "P1", "peerName": "iPhone", "code": "424242"}}})
    check("accepts the right code", "paired" in answer, json.dumps(answer))
    secret = wire.from_base64(answer["paired"]["secret"]) if "paired" in answer else b""
    check("secret is 32 bytes", len(secret) == 32)
    check("peer was stored", store.secret("P1") == secret)

    answer = caller.ask({"pair": {"_0": {"peerID": "P2", "peerName": "other", "code": "424242"}}})
    check("the code works only once", "failure" in answer)

    print("commands")
    envelope = wire.signed_envelope(wire.command_status(), "P1", secret)
    answer = caller.ask({"command": {"_0": envelope}})
    check("signed status is accepted", "status" in answer, json.dumps(answer))
    check("starts idle", answer.get("status", {}).get("_0", {}).get("activity") == "idle")

    answer = caller.ask({"command": {"_0": envelope}})
    check("the same nonce is refused", "failure" in answer and "already used" in answer["failure"]["reason"])

    forged = wire.signed_envelope(wire.command_status(), "P1", b"\x00" * 32)
    answer = caller.ask({"command": {"_0": forged}})
    check("a wrong secret is refused", "failure" in answer and "signed" in answer["failure"]["reason"])

    stranger = wire.signed_envelope(wire.command_status(), "NOPE", secret)
    answer = caller.ask({"command": {"_0": stranger}})
    check("an unknown device is refused", "failure" in answer and "not paired" in answer["failure"]["reason"])

    old = wire.signed_envelope(wire.command_status(), "P1", secret, issued_at=time.time() - 600)
    answer = caller.ask({"command": {"_0": old}})
    check("an old command is refused", "failure" in answer and "too old" in answer["failure"]["reason"])

    far = wire.signed_envelope(wire.command_set_location(91.0, 0.0), "P1", secret)
    answer = caller.ask({"command": {"_0": far}})
    check("impossible coordinates are refused", "failure" in answer)

    print("location")
    move = wire.signed_envelope(wire.command_set_location(48.8584, 2.2945), "P1", secret)
    answer = caller.ask({"command": {"_0": move}})
    body = answer.get("status", {}).get("_0", {})
    check("setLocation is accepted", "status" in answer, json.dumps(answer))
    check("it reports the coordinates", body.get("latitude") == 48.8584 and body.get("longitude") == 2.2945)
    check("it leaves idle", body.get("activity") != "idle", json.dumps(body))

    stop = wire.signed_envelope(wire.command_clear_location(), "P1", secret)
    answer = caller.ask({"command": {"_0": stop}})
    body = answer.get("status", {}).get("_0", {})
    check("clearLocation returns to idle", body.get("activity") == "idle", json.dumps(body))

    print("rubbish")
    caller.socket.sendall(b"not json at all\n")
    time.sleep(0.2)
    answer = caller.ask(wire.response_frame(wire.failure_response("ping")))
    check("survives a broken frame", "failure" in answer)

    caller.close()
    daemon.shutdown()
    server.shutdown()

    print()
    if failures:
        print("%d checks failed: %s" % (len(failures), ", ".join(failures)))
        return 1
    print("every check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
