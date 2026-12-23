#!/bin/sh
# Build dist/pcless-sound-manager_<version>_all.deb (run on Debian/Ubuntu/Lubuntu).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
VERSION=$(sed -n 's/^__version__ = "\([^"]*\)".*/\1/p' "$ROOT/pcless_sound/__init__.py")
PKG=pcless-sound-manager
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/DEBIAN" "$STAGE/usr/bin" "$STAGE/usr/lib/$PKG/pcless_sound" \
         "$STAGE/usr/share/applications" "$STAGE/usr/share/doc/$PKG"
cp "$ROOT"/pcless_sound/*.py "$STAGE/usr/lib/$PKG/pcless_sound/"
cp "$HERE/$PKG.desktop" "$STAGE/usr/share/applications/"
cp "$ROOT/README.md" "$STAGE/usr/share/doc/$PKG/"
cat > "$STAGE/usr/bin/$PKG" <<'LAUNCHER'
#!/bin/sh
PYTHONPATH="/usr/lib/pcless-sound-manager${PYTHONPATH:+:$PYTHONPATH}" exec /usr/bin/python3 -m pcless_sound "$@"
LAUNCHER
cat > "$STAGE/DEBIAN/control" <<CONTROL
Package: $PKG
Version: $VERSION
Section: sound
Priority: optional
Architecture: all
Depends: python3 (>= 3.6), python3-tk, ffmpeg, alsa-utils
Maintainer: PCLess Sound Manager <noreply@localhost>
Description: Prepare sound tracks for PCLess interface boards
 Converts audio, evens out the volume, writes numbered tracks to the board's
 microSD card with a backup, and tests them over the LAN.
CONTROL
find "$STAGE" -type d -exec chmod 0755 {} +
find "$STAGE/usr" -type f -exec chmod 0644 {} +
chmod 0755 "$STAGE/usr/bin/$PKG"
mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/${PKG}_${VERSION}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$OUT"
echo "built $OUT"
