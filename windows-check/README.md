# Does Location Changer work on Windows?

Location Changer moves an iPhone's GPS from a computer. Today that computer has
to be a Mac. This small program answers one question: could a Windows PC do the
same job? Running it takes about five minutes and tells me what I cannot find
out on my own, because I do not own a Windows machine.

It installs nothing and changes nothing on your PC. It asks your iPhone to show
a test location for about ten seconds and then puts the real one back.

## What you need

- A Windows PC.
- An iPhone running **iOS 17.4 or newer**. Older versions need a driver that
  this check cannot use, and the check will say so.
- The cable.

If Windows has never met this iPhone before, install **Apple Devices** from the
Microsoft Store and open it once, so Windows learns how to talk to the phone.

## On the iPhone, once

Open **Settings → Privacy & Security → Developer Mode**, turn it on, and let the
phone restart. If you do not see Developer Mode, run the check once anyway: that
makes the entry appear, and then you can turn it on and run the check again.

## Running it

1. Unzip the whole folder somewhere, for example on the Desktop.
2. Plug the iPhone in, unlock it, and tap **Trust** if it asks.
3. Double-click **location-changer-check.exe** inside the folder.
4. Windows will likely say *"Windows protected your PC"*. That warning appears
   for any program without a paid signing certificate, which this test build has
   not got. Click **More info**, then **Run anyway**.
5. Do **not** run it as administrator. Whether it works without administrator
   rights is the main thing being measured.
6. Follow what the window says. At one point it will ask you to look at Maps on
   the iPhone and answer y or n.

## Afterwards

The folder will contain **location-changer-windows-report.txt**. Please send
that file back. It holds what the window printed: your Windows version, your
iPhone's name, model and iOS version, and what each step did. Nothing else.

If the window closes instantly or the check breaks, the report file is still
worth sending — a failure is an answer too.

Questions or problems: https://github.com/egorlb/share-pin-gps/issues

Thank you. This genuinely decides whether a Windows version gets built.
