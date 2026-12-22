# Pelican

Send photos and files from an iPhone straight to a Windows PC, encrypted, over your own Wi-Fi. In any app: **Share**, then **Send with Pelican**.

- **Windows app:** [download Pelican.exe](https://github.com/hichamAbd/Pelican/releases/latest)
- **iPhone:** in Pelican, choose **Add an iPhone** and scan the code. It opens the [setup page](https://hichamabd.github.io/Pelican/).

## How it stays private

- Files go from the phone to the PC directly. No account, no server in between, no tracking.
- The PC makes its own certificate. The QR code on its screen carries it to the iPhone, which then refuses any computer pretending to be that PC. The key that signed it is thrown away at once, and it is valid for that PC's name only.
- Each iPhone gets its own key, using a 6-digit code that works once. The PC keeps only a fingerprint of the key. Removing an iPhone in Pelican blocks it at once.

## What is stored, and where

- On the PC: `%LOCALAPPDATA%\Pelican` (paired iPhones, list of received files, certificate). Files land in `Downloads\Pelican`, or the folder chosen in Settings.
- On the iPhone: `pelican-key.txt` in the Shortcuts folder of iCloud Drive. It only allows sending files to that PC.

## Closing the door

The switch under Pelican's name: **Ready** opens port 48620, **Offline** closes it. Pelican remembers the choice after a restart. The menu of its icon near the clock does the same, and the icon turns grey while offline.

## New versions

Settings (the gear), **Check for updates**. Pelican asks GitHub only when you tap it, and installs the file only if it is exactly the one GitHub announced.

## Removing it

Settings, **Uninstall**. Received files stay. On the iPhone: Settings, General, VPN & Device Management, Pelican, Remove Profile, then delete the Shortcut.
