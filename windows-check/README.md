# When Share Pin GPS will not work on your PC

This folder holds a check. It is for people who installed **Share Pin GPS** and found that it could not reach their iPhone, or could not hold a location. It installs nothing and changes nothing on the PC. It asks the iPhone to show a test location for about ten seconds and then puts the real one back.

Run it, send the report it writes, and we can see what your PC and your iPhone actually said to each other. "It does not work" alone is very hard to act on.

Get Share Pin GPS itself from the [latest release](https://github.com/egorlb/share-pin-gps/releases/latest). You do not need this check unless something went wrong.

## What you need

- A 64-bit Windows 10 or 11 PC.
- An iPhone on iOS 17.4 or newer. Older versions need a driver this check cannot use, and it will say so.
- The cable.

If Windows has never met this iPhone, install [iTunes](https://www.apple.com/itunes/download/win64) and open it once, so Windows learns how to talk to the phone.

## On the iPhone, once

Open **Settings → Privacy & Security → Developer Mode**, turn it on, and let the phone restart. If Developer Mode is not there, run the check once anyway: that makes the entry appear, and then you can turn it on and run the check again.

## Running it

1. Unzip the whole folder somewhere, the Desktop for example.
2. Plug the iPhone in, unlock it, and tap **Trust** if it asks.
3. Double-click **location-changer-check.exe** inside the folder.
4. Windows will likely say "Windows protected your PC". The file is not digitally signed, so Windows SmartScreen shows a warning. It does not mean that viruses or other threats were found in the file. If you trust the source of the file, click **More info**, and then **Run anyway**.
5. Do not run it as administrator. Share Pin GPS does not need administrator rights, and the check is measuring the same thing.
6. Follow what the window says. At one point it asks you to look at Maps on the iPhone and answer y or n.

## Afterwards

The folder will contain **location-changer-windows-report.txt**. Send that file back. It holds what the window printed: your Windows version, your iPhone's name, model and iOS version, and what each step did. Nothing else.

If the window closes instantly or the check breaks, the report is still worth sending — a failure is an answer too.

Questions or problems: https://github.com/egorlb/share-pin-gps/issues
