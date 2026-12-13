#!/bin/sh
# Pack dist/Stamma (from PyInstaller) into dist/stamma_amd64.deb.  Usage: build-deb.sh VERSION
set -e
VERSION="${1:-0.0.0}"
ROOT=build/deb
rm -rf "$ROOT"
mkdir -p "$ROOT/DEBIAN" "$ROOT/opt" "$ROOT/usr/share/applications" "$ROOT/usr/bin" \
         "$ROOT/usr/share/icons/hicolor/256x256/apps" "$ROOT/usr/share/doc/stamma"
cp -r dist/Stamma "$ROOT/opt/stamma"
ln -s /opt/stamma/Stamma "$ROOT/usr/bin/stamma"
cp installer/linux/stamma.desktop "$ROOT/usr/share/applications/"
python3 -c "from PIL import Image; Image.open('assets/icon.png').resize((256, 256), Image.LANCZOS).save('$ROOT/usr/share/icons/hicolor/256x256/apps/stamma.png')"
cp LICENSE "$ROOT/usr/share/doc/stamma/copyright"
SIZE=$(du -sk "$ROOT" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<CTRL
Package: stamma
Version: $VERSION
Section: sound
Priority: optional
Architecture: amd64
Maintainer: Jon Solberg <https://github.com/jonsolberg>
Installed-Size: $SIZE
Depends: libportaudio2, libasound2-plugins, pulseaudio-utils, libxcb-cursor0, libegl1, libxkbcommon-x11-0
Homepage: https://github.com/jonsolberg/stamma
Description: Hear each instrument in any song on your computer
 Stämma splits the music an app plays (Spotify, a browser, any player) into
 vocals, bass, keys, guitar, drums and other, live, and lets you choose what
 you hear. Record the parts with a click and BPM, or split a music file.
CTRL
fakeroot dpkg-deb --build -Zxz "$ROOT" dist/stamma_amd64.deb
ls -l dist/stamma_amd64.deb
