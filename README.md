# Share Pin GPS

The helper for the Share Pin iPhone app. It moves the iPhone's own GPS, so Maps, Find My and anything else that asks the system where you are report the place you picked.

It runs on a Mac or on a Windows PC. You need one of them, and the iPhone, paired once over a cable.

## Mac

**[Share-Pin-GPS.dmg](https://github.com/egorlb/share-pin-gps/releases/latest/download/Share-Pin-GPS.dmg)** — always the current version.

Needs macOS 14 or newer. Signed with a Developer ID certificate and notarized by Apple.

1. Open the disk image and drag **Share Pin GPS** into Applications.
2. Launch it. Nothing opens: no window, no Dock icon. Look at the top right of the screen, left of the clock, for a small crossed-out paper plane — that is it. Click it.

   ![Share Pin GPS in the menu bar](docs/menu-bar.png)

3. Connect your iPhone with a cable, then press “Set up an iPhone…” in the menu bar panel.

The cable is only needed for that one pairing. To go without it afterwards, keep the iPhone plugged in, open Finder, click it in the sidebar under **Locations**, and turn on “Show this iPhone when on Wi-Fi”. Until you do, the Mac can only reach the phone on the cable.

## Windows

**[Share-Pin-GPS-Setup.exe](https://github.com/egorlb/share-pin-gps/releases/latest/download/Share-Pin-GPS-Setup.exe)** — always the current version.

Needs 64-bit Windows 10 or 11, and an iPhone on iOS 17.4 or newer. Nothing else: no driver, no administrator, no iTunes. On an older iPhone, install [iTunes](https://www.apple.com/itunes/download/win64) first, so Windows can talk to the phone at all.

### Windows will warn you about this file

The file is not digitally signed, so Windows SmartScreen shows a warning. It does not mean that viruses or other threats were found in the file. If you trust the source of the file, click **More info**, and then **Run anyway**.

If your antivirus quarantines it instead, the reason is much the same: the file is Python packed into an executable, which some scanners treat as suspicious on sight.

### Install

1. Run the installer. It puts the app in your own user folder, so it never asks for an administrator password.
2. Leave **Start Share Pin GPS when I sign in** ticked if you want it there after every reboot.
3. The app has no window and no taskbar button. Look at the bottom right of the screen, near the clock, for its icon — the same little map with a pin that the installer wears. You may have to click the arrow that hides extra icons first. Click it.

   The icon is greyed down while nothing is being held and goes back to full colour while a place is, so it alone tells you whether it is working.
4. Connect your iPhone with a cable. Unlock the phone, and tap **Trust** if it asks.
5. Choose **Pair the iPhone on the cable**. The PC writes the pairing straight into the app on the phone — there is nothing to type anywhere.
6. Open the app on the phone and go to its GPS screen. It picks the pairing up on its own and finds the PC.

The cable is only needed for that one pairing. After it, the phone finds the PC over Wi-Fi, as long as both are on the same network.

### If it does not work

The menu has **Open the log**. It records what the app tried and what the phone answered, and it is the first thing worth reading. Then open an issue here with those lines.

The Windows helper is newer than the Mac one and has been through far fewer hands. Tell us what broke — that is how it gets fixed.
