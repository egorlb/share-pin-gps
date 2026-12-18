import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
import uuid


def use_utf8_output():
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


BONJOUR_TYPE = "_sharepin._tcp"
IDENTITY_FILE_NAME = "sharepin-pairing.json"
ACCEPTABLE_CLOCK_SKEW = 120.0


def encode_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def seconds(moment):
    whole = int(moment)
    return whole if whole == moment else moment


def to_base64(raw):
    return base64.b64encode(raw).decode("ascii")


def from_base64(text):
    return base64.b64decode(text)


def command_status():
    return {"status": {}}


def command_set_location(latitude, longitude):
    return {"setLocation": {"latitude": latitude, "longitude": longitude}}


def command_clear_location():
    return {"clearLocation": {}}


def read_command(body):
    decoded = json.loads(body.decode("utf-8"))
    name = next(iter(decoded))
    payload = decoded[name] or {}
    if name == "setLocation":
        return "setLocation", (payload["latitude"], payload["longitude"])
    return name, None


def status_response(activity, device_name=None, latitude=None, longitude=None, detail=None):
    body = {"activity": activity}
    if device_name is not None:
        body["deviceName"] = device_name
    if latitude is not None:
        body["latitude"] = latitude
    if longitude is not None:
        body["longitude"] = longitude
    if detail is not None:
        body["detail"] = detail
    return {"status": {"_0": body}}


def paired_response(peer_id, secret):
    return {"paired": {"peerID": peer_id, "secret": to_base64(secret)}}


def failure_response(reason):
    return {"failure": {"reason": reason}}


def response_frame(response):
    return {"response": {"_0": response}}


def frame_line(frame):
    return encode_json(frame) + b"\n"


def read_frame(line):
    decoded = json.loads(line.decode("utf-8"))
    name = next(iter(decoded))
    payload = decoded[name]
    if name in ("pair", "command", "response"):
        return name, payload["_0"]
    return name, payload


def sign(body, nonce, issued_at, secret):
    message = bytes(body) + nonce.encode("utf-8") + str(int(issued_at)).encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).digest()


def signed_envelope(command, peer_id, secret, nonce=None, issued_at=None):
    body = encode_json(command)
    nonce = nonce or str(uuid.uuid4()).upper()
    issued_at = time.time() if issued_at is None else issued_at
    return {
        "peerID": peer_id,
        "nonce": nonce,
        "issuedAt": seconds(issued_at),
        "body": to_base64(body),
        "signature": to_base64(sign(body, nonce, issued_at, secret)),
    }


class ReplayCache:
    def __init__(self, lifetime=ACCEPTABLE_CLOCK_SKEW * 2):
        self.lifetime = lifetime
        self.seen = {}

    def claim(self, nonce, now=None):
        now = time.time() if now is None else now
        self.seen = {key: when for key, when in self.seen.items() if now - when < self.lifetime}
        if nonce in self.seen:
            return False
        self.seen[nonce] = now
        return True


def verify(envelope, secret, replay_cache, now=None):
    if secret is None:
        return "unknownPeer"
    now = time.time() if now is None else now
    body = from_base64(envelope["body"])
    issued_at = envelope["issuedAt"]
    expected = sign(body, envelope["nonce"], issued_at, secret)
    if not hmac.compare_digest(expected, from_base64(envelope["signature"])):
        return "badSignature"
    if abs(now - issued_at) > ACCEPTABLE_CLOCK_SKEW:
        return "staleTimestamp"
    if not replay_cache.claim(envelope["nonce"], now):
        return "replayed"
    return None


def make_secret():
    return secrets.token_bytes(32)


def make_nonce():
    return str(uuid.uuid4()).upper()


def make_pairing_code():
    return "%06d" % secrets.randbelow(1000000)


def provisioned_identity(host_id, host_name, peer_id, secret, provisioned_at=None):
    provisioned_at = time.time() if provisioned_at is None else provisioned_at
    return {
        "hostID": host_id,
        "hostName": host_name,
        "peerID": peer_id,
        "secret": to_base64(secret),
        "provisionedAt": seconds(provisioned_at),
    }


def self_check():
    when = 1700000000
    secret = bytes([1, 2, 3, 4, 5, 6, 7, 8])
    body = b'{"status":{}}'
    status = {"activity": "holding", "deviceName": "iPhone", "latitude": 1.5, "longitude": 2.5}

    expected = {
        "ControlCommand.status": b'{"status":{}}',
        "ControlCommand.setLocation": b'{"setLocation":{"latitude":48.1,"longitude":-2.25}}',
        "ControlCommand.clearLocation": b'{"clearLocation":{}}',
        "ControlResponse.status": b'{"status":{"_0":{"activity":"holding","deviceName":"iPhone","latitude":1.5,"longitude":2.5}}}',
        "ControlResponse.paired": b'{"paired":{"peerID":"peer-1","secret":"AQIDBAUGBwg="}}',
        "ControlResponse.failure": b'{"failure":{"reason":"nope"}}',
        "ControlFrame.command": b'{"command":{"_0":{"body":"eyJzdGF0dXMiOnt9fQ==","issuedAt":1700000000,"nonce":"N1","peerID":"peer-1","signature":"CQk="}}}',
        "ControlFrame.pair": b'{"pair":{"_0":{"code":"123456","peerID":"p","peerName":"Egor iPhone"}}}',
        "ControlFrame.response": b'{"response":{"_0":{"status":{"_0":{"activity":"holding","deviceName":"iPhone","latitude":1.5,"longitude":2.5}}}}}',
        "ProvisionedIdentity": b'{"hostID":"h1","hostName":"Egor Mac","peerID":"p","provisionedAt":1700000000,"secret":"AQIDBAUGBwg="}',
    }

    envelope = {
        "peerID": "peer-1",
        "nonce": "N1",
        "issuedAt": when,
        "body": to_base64(body),
        "signature": to_base64(bytes([9, 9])),
    }

    produced = {
        "ControlCommand.status": encode_json(command_status()),
        "ControlCommand.setLocation": encode_json(command_set_location(48.1, -2.25)),
        "ControlCommand.clearLocation": encode_json(command_clear_location()),
        "ControlResponse.status": encode_json(status_response("holding", "iPhone", 1.5, 2.5)),
        "ControlResponse.paired": encode_json(paired_response("peer-1", secret)),
        "ControlResponse.failure": encode_json(failure_response("nope")),
        "ControlFrame.command": encode_json({"command": {"_0": envelope}}),
        "ControlFrame.pair": encode_json({"pair": {"_0": {"peerID": "p", "peerName": "Egor iPhone", "code": "123456"}}}),
        "ControlFrame.response": encode_json(response_frame(status_response("holding", "iPhone", 1.5, 2.5))),
        "ProvisionedIdentity": encode_json(provisioned_identity("h1", "Egor Mac", "p", secret, when)),
    }

    failures = []
    for name in expected:
        if produced[name] != expected[name]:
            failures.append(name + "\n  swift:  " + expected[name].decode() + "\n  python: " + produced[name].decode())

    expected_hmac = "d9559e0dc7c47607ab7ed9dd3f29ff8ddb74d8297f237e28654f897a914dfe3e"
    produced_hmac = sign(body, "N1", when, secret).hex()
    if produced_hmac != expected_hmac:
        failures.append("hmac\n  swift:  " + expected_hmac + "\n  python: " + produced_hmac)

    if failures:
        print("these samples do not match Swift:")
        for failure in failures:
            print(failure)
        return 1

    print("all %d samples match Swift, signature included" % (len(expected) + 1))
    return 0


if __name__ == "__main__":
    use_utf8_output()
    raise SystemExit(self_check())
