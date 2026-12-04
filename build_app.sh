#!/bin/sh
# Builds the stand-alone app on macOS or Linux:  sh build_app.sh   (the app is made for the system you build on)
cd "$(dirname "$0")" || exit 1
python3 -m pip install -r requirements.txt pyinstaller || exit 1
python3 -m PyInstaller --noconfirm --clean cbt_portal.spec || exit 1
cp README_APP.txt dist/CBT_Portal/README.txt
echo
echo "DONE. The finished app is the folder dist/CBT_Portal  (run ./CBT_Portal inside it)"
