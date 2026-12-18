import os
import subprocess
import sys
import threading
import time

import companion
import pmd

APP_NAME = "Share Pin GPS"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

WORDS = {
    "idle": "Waiting for the iPhone",
    "connecting": "Connecting",
    "holding": "Holding your location",
    "retrying": "Reconnecting",
    "deviceLocked": "Unlock the iPhone",
}


def log_path():
    return os.path.join(companion.support_folder(), "log.txt")


def write_log(text):
    line = time.strftime("%Y-%m-%d %H:%M:%S") + "  " + text
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except (OSError, ValueError):
            pass
    try:
        with open(log_path(), "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def autostart_enabled():
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(enabled):
    if os.name != "nt":
        return False
    import winreg

    target = '"' + sys.executable + '"'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, target)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except OSError:
                    pass
        return True
    except OSError:
        return False


def open_folder(path):
    try:
        if os.name == "nt":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except OSError:
        pass


ICON_FILE = "share-pin.ico"


def icon_path():
    root = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(root, ICON_FILE)


def app_icon(size):
    from PIL import Image

    try:
        picture = Image.open(icon_path())
        picture.size = (size, size)
        return picture.convert("RGBA")
    except Exception:
        return None


def faded(artwork):
    from PIL import Image, ImageEnhance

    muted = ImageEnhance.Color(artwork).enhance(0.25)
    muted = ImageEnhance.Brightness(muted).enhance(0.9)
    alpha = muted.getchannel("A").point(lambda level: int(level * 0.75))
    muted.putalpha(alpha)
    return muted


def make_image(active):
    from PIL import Image, ImageDraw

    size = 64
    artwork = app_icon(size)
    if artwork is not None:
        if active:
            return artwork
        return faded(artwork)

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    body = (10, 132, 255, 255)
    halo = (255, 255, 255, 235)
    pen.ellipse((6, 2, 58, 54), outline=halo, width=10)
    pen.polygon([(21, 44), (43, 44), (32, 63)], fill=halo)
    pen.ellipse((8, 4, 56, 52), outline=body, width=6)
    pen.polygon([(24, 46), (40, 46), (32, 60)], fill=body)
    if active:
        pen.ellipse((24, 20, 40, 36), fill=body)
    return image


class TrayApp:
    def __init__(self):
        self.store = companion.PeerStore()
        self.daemon = companion.LocationDaemon(write_log)
        self.center = companion.ControlCenter(self.store, self.daemon, write_log)
        self.server = None
        self.zeroconf = None
        self.info = None
        self.icon = None
        self.active = False

    def start_service(self):
        self.server = companion.ControlServer(self.center)
        port = self.server.server_address[1]
        self.zeroconf, self.info = companion.advertise(port, write_log)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        write_log("ready on port " + str(port))

    def stop_service(self):
        self.daemon.shutdown()
        if self.server:
            self.server.shutdown()
        if self.zeroconf and self.info:
            self.zeroconf.unregister_service(self.info)
            self.zeroconf.close()

    def state_text(self):
        body = self.daemon.status()["status"]["_0"]
        text = WORDS.get(body["activity"], body["activity"])
        detail = body.get("detail")
        if detail and body["activity"] != "holding":
            text += " - " + detail
        return text

    def known_text(self):
        peers = self.store.all()
        if not peers:
            return "No iPhone paired yet"
        return "Paired: " + ", ".join(peer["name"] for peer in peers)

    def pair_now(self, icon=None, item=None):
        write_log("pairing over the cable")
        if companion.pair_over_cable(self.store, write_log):
            self.notify("Paired", "This iPhone can now use this computer.")
        else:
            self.notify("Not paired", "Plug the iPhone in, unlock it, and try again.")

    def forget_all(self, icon=None, item=None):
        for peer in self.store.all():
            self.store.forget(peer["id"])
        write_log("forgot every paired iPhone")
        self.notify("Forgotten", "No iPhone can use this computer now.")

    def show_log(self, icon=None, item=None):
        open_folder(log_path())

    def toggle_autostart(self, icon=None, item=None):
        set_autostart(not autostart_enabled())

    def quit(self, icon=None, item=None):
        write_log("quitting")
        self.stop_service()
        if self.icon:
            self.icon.stop()

    def notify(self, title, message):
        try:
            if self.icon:
                self.icon.notify(message, title)
        except Exception:
            pass

    def refresh(self):
        while True:
            time.sleep(2)
            if not self.icon:
                continue
            body = self.daemon.status()["status"]["_0"]
            active = body["activity"] == "holding"
            if active != self.active:
                self.active = active
                try:
                    self.icon.icon = make_image(active)
                except Exception:
                    pass
            try:
                self.icon.title = APP_NAME + " - " + self.state_text()
                self.icon.update_menu()
            except Exception:
                pass

    def run(self):
        import pystray

        self.start_service()
        menu = pystray.Menu(
            pystray.MenuItem(lambda item: self.state_text(), None, enabled=False),
            pystray.MenuItem(lambda item: self.known_text(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Pair the iPhone on the cable", self.pair_now),
            pystray.MenuItem("Forget every iPhone", self.forget_all),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Start with Windows",
                self.toggle_autostart,
                checked=lambda item: autostart_enabled(),
                visible=os.name == "nt",
            ),
            pystray.MenuItem("Open the log", self.show_log),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self.quit),
        )
        self.icon = pystray.Icon(APP_NAME, make_image(False), APP_NAME, menu)
        threading.Thread(target=self.refresh, daemon=True).start()
        self.icon.run()


def main():
    companion.wire.use_utf8_output()
    write_log("starting " + APP_NAME)
    TrayApp().run()
    return 0


def check_pmd(report):
    report.write("\npymobiledevice3, from inside this build\n")
    trouble = 0

    exit_code, text = pmd.run(["usbmux", "list"])
    report.write("  over the cable: exit %d  %s\n" % (exit_code, text.strip()[:160]))
    if "[" not in text and "usbmuxd" not in text:
        report.write("  it said nothing we recognise over the cable\n")
        trouble = 1

    exit_code, text = pmd.run(["remote", "browse", "--timeout", "1"], timeout=40)
    report.write("  through the tunnel: exit %d  %s\n" % (exit_code, text.strip()[:160]))
    if "{" not in text and "[" not in text:
        report.write("  the tunnel route did not answer\n")
        trouble = 1

    return trouble


def run_selftest(report_path):
    import selftest

    with open(report_path, "w", encoding="utf-8", buffering=1) as report:
        stdout, stderr = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = report
        try:
            code = selftest.main()
        except Exception as error:
            report.write("crashed: %r\n" % (error,))
            code = 1
        finally:
            sys.stdout, sys.stderr = stdout, stderr
        if code == 0:
            code = check_pmd(report)
        report.write("exit %d\n" % code)
        report.flush()
        os.fsync(report.fileno())
    os._exit(code)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--pmd":
        sys.argv = ["pymobiledevice3"] + sys.argv[2:]
        from pymobiledevice3.__main__ import main as pmd_main

        sys.exit(pmd_main())
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest":
        sys.exit(run_selftest(sys.argv[2]))
    sys.exit(main())
