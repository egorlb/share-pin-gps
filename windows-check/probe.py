import ctypes
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
from datetime import datetime

PROBE_VERSION = "1"
TEST_LATITUDE = "48.858370"
TEST_LONGITUDE = "2.294481"
TEST_PLACE = "the Eiffel Tower in Paris"
TUNNEL_WAIT = 45
HOLD_SECONDS = 10
REPORT_NAME = "location-changer-windows-report.txt"

transcript = []


def say(text=""):
    print(text, flush=True)
    transcript.append(text)


def heading(text):
    say()
    say(text)
    say("-" * len(text))


def quoted(text):
    body = (text or "").strip()
    if not body:
        return
    for line in body.splitlines()[-40:]:
        say("    " + line)


def pmd_command(args):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--pmd"] + list(args)
    return [sys.executable, os.path.abspath(__file__), "--pmd"] + list(args)


def run_pmd(args, timeout):
    try:
        done = subprocess.run(
            pmd_command(args),
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired as expired:
        gathered = ""
        for chunk in (expired.stdout, expired.stderr):
            if isinstance(chunk, bytes):
                chunk = chunk.decode("utf-8", "replace")
            if chunk:
                gathered += chunk
        return 124, gathered + "\nthe command ran out of time"
    except OSError as problem:
        return 125, str(problem)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def start_pmd(args):
    return subprocess.Popen(
        pmd_command(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        encoding="utf-8",
        errors="replace",
    )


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


def is_admin():
    if os.name != "nt":
        return os.geteuid() == 0
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def ask(question):
    try:
        answer = input(question + " ").strip().lower()
    except EOFError:
        return "no answer"
    if answer.startswith("y"):
        return "yes"
    if answer.startswith("n"):
        return "no"
    return answer or "no answer"


def version_at_least(version, floor):
    def parts(value):
        found = re.findall(r"\d+", value or "")
        return [int(number) for number in found[:3]] or [0]

    left = parts(version)
    right = parts(floor)
    while len(left) < len(right):
        left.append(0)
    return left >= right


def pick_device():
    code, output = run_pmd(["usbmux", "list"], 30)
    if code != 0:
        return None, code, output
    try:
        entries = json.loads(output[output.find("[") : output.rfind("]") + 1])
    except (ValueError, IndexError):
        return None, code, output
    best = None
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
        if best is None or device["link"] == "USB":
            best = device
    return best, code, output


def write_report():
    folder = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
    path = os.path.join(folder, REPORT_NAME)
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(transcript) + "\n")
    except OSError:
        return None
    return path


def main():
    say("Location Changer - Windows check " + PROBE_VERSION)
    say("This does not install anything and changes nothing on your computer.")
    say("It asks your iPhone to show a test location for a few seconds, then puts it back.")

    heading("1. This computer")
    say("Windows:   " + platform.platform())
    say("Processor: " + (platform.machine() or "unknown"))
    say("Python:    " + platform.python_version())
    admin = is_admin()
    say("Running as administrator: " + ("yes" if admin else "no"))
    if admin:
        say("NOTE: please run this again WITHOUT administrator rights afterwards.")
        say("Whether it works without them is the main thing being measured here.")

    heading("2. Is the iPhone visible?")
    device, code, output = pick_device()
    if device is None:
        say("RESULT: no iPhone found.")
        say("Connect it with a cable, unlock it, and tap Trust on the phone.")
        say("If Windows has never seen this iPhone, install Apple Devices from the")
        say("Microsoft Store first, open it once, and then run this check again.")
        quoted(output)
        return 2
    say("RESULT: found it.")
    say("Name:  " + device["name"])
    say("Model: " + device["model"])
    say("iOS:   " + device["version"])
    say("Link:  " + device["link"])
    udid = device["udid"]

    heading("3. Is the iOS version new enough?")
    if device["version"] == "unknown":
        say("RESULT: could not read the version. Carrying on anyway.")
    elif version_at_least(device["version"], "17.4"):
        say("RESULT: yes, iOS " + device["version"] + " is new enough.")
    else:
        say("RESULT: iOS " + device["version"] + " is older than 17.4.")
        say("On Windows, anything below 17.4 needs an extra driver, so the rest")
        say("of this check will probably fail. That is useful to know too.")

    heading("4. Is Developer Mode on?")
    code, output = run_pmd(["amfi", "developer-mode-status"], 30)
    if code == 0 and "true" in output.lower():
        say("RESULT: yes.")
    else:
        say("RESULT: it looks off, or could not be read.")
        say("On the iPhone open Settings, then Privacy & Security, then Developer Mode,")
        say("turn it on and restart the phone. Then run this check again.")
        quoted(output)

    heading("5. Can the tunnel be opened?")
    say("This is the step that matters most. It may take up to a minute.")
    process = start_pmd(["remote", "start-tunnel", "--native", "--udid", udid])
    killer = threading.Timer(TUNNEL_WAIT, process.kill)
    killer.start()
    tunnel_lines = []
    endpoint = None
    try:
        while True:
            line = process.stdout.readline()
            if not line:
                break
            tunnel_lines.append(line.rstrip())
            endpoint = rsd_endpoint("\n".join(tunnel_lines))
            if endpoint:
                break
    finally:
        killer.cancel()
    tunnel_text = "\n".join(tunnel_lines)

    if endpoint is None:
        say("RESULT: the tunnel did not open.")
        if "root" in tunnel_text.lower() or "admin" in tunnel_text.lower():
            say("It asked for elevated rights.")
        say("Everything the tool printed:")
        quoted(tunnel_text)
        process.kill()
        return 3

    say("RESULT: the tunnel opened" + ("" if admin else " without administrator rights") + ".")
    say("Address: " + endpoint[0] + " port " + str(endpoint[1]))

    heading("6. Does the location actually change?")
    say("Setting the iPhone to " + TEST_PLACE + ".")
    mover = start_pmd(
        [
            "developer",
            "dvt",
            "simulate-location",
            "set",
            "--rsd",
            endpoint[0],
            str(endpoint[1]),
            "--",
            TEST_LATITUDE,
            TEST_LONGITUDE,
        ]
    )
    time.sleep(HOLD_SECONDS)
    alive = mover.poll() is None
    say("The command is " + ("still running." if alive else "no longer running."))
    say()
    say("Now look at the iPhone: open Maps and see where the blue dot is.")
    answer = ask("Is the iPhone showing Paris? Type y or n and press Enter:")
    say("Answer: " + answer)

    heading("7. Putting the location back")
    code, output = run_pmd(
        [
            "developer",
            "dvt",
            "simulate-location",
            "clear",
            "--rsd",
            endpoint[0],
            str(endpoint[1]),
        ],
        30,
    )
    for ending in (mover, process):
        try:
            ending.kill()
        except Exception:
            pass
    say("RESULT: " + ("done." if code == 0 else "the reset command complained."))
    if code != 0:
        quoted(output)
    say("The real location comes back by itself once the tunnel is closed.")

    heading("Verdict")
    if answer == "yes":
        say("It works on this computer, and the tunnel opened" + (" WITH" if admin else " WITHOUT") + " administrator rights.")
    elif answer == "no":
        say("The tunnel opened but the iPhone did not move. The report shows how far it got.")
    else:
        say("The tunnel opened. Nobody confirmed what the iPhone showed.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--pmd":
        sys.argv = ["pymobiledevice3"] + sys.argv[2:]
        from pymobiledevice3.__main__ import main as pmd_main

        sys.exit(pmd_main())

    status = 1
    try:
        status = main()
    except KeyboardInterrupt:
        say()
        say("Stopped by the person running it.")
    except Exception as problem:
        say()
        say("The check itself broke: " + repr(problem))
    saved = write_report()
    say()
    if saved:
        say("A copy of everything above was saved to:")
        say("    " + saved)
        say("Please send that file to the developer. It holds no personal data")
        say("beyond your iPhone's name, model and iOS version.")
    try:
        input("Press Enter to close this window. ")
    except EOFError:
        pass
    sys.exit(status)
