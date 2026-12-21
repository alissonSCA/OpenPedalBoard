#!/usr/bin/env bash
# Empacota o OpenPedalBoard para Linux a partir de dist/OpenPedalBoard (saída do PyInstaller).
# Gera em dist/:
#   OpenPedalBoard-<versão>-x86_64.AppImage   roda em qualquer distro, sem instalar
#   openpedalboard_<versão>_amd64.deb          Debian/Ubuntu/Mint (instala em /opt)
#   OpenPedalBoard-<versão>-linux-x86_64.tar.gz pasta pronta para descompactar e rodar
#
# Uso: packaging/linux/build-linux.sh <versão>
set -euo pipefail

VERSION="${1:-0.2.0}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DIST="$ROOT/dist"
APP="$DIST/OpenPedalBoard"
ICONS="$ROOT/src/openpedalboard/gui/icons"
APP_ID="io.github.alissonsca.OpenPedalBoard"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

[ -x "$APP/openpedalboard" ] || { echo "Rode o PyInstaller antes (dist/OpenPedalBoard)"; exit 1; }

desktop_file() {  # $1 = comando Exec
  cat <<DESK
[Desktop Entry]
Type=Application
Name=OpenPedalBoard
GenericName=Virtual Pedalboard
GenericName[pt_BR]=Pedaleira virtual
Comment=Open source pedalboard for guitar, bass, voice and keys
Comment[pt_BR]=Pedalboard virtual open source para guitarra, baixo, voz e teclado
Exec=$1
Icon=openpedalboard
Terminal=false
Categories=AudioVideo;Audio;Music;
Keywords=guitar;bass;pedal;effects;amp;nam;lv2;vst3;guitarra;pedaleira;
StartupNotify=true
StartupWMClass=OpenPedalBoard
DESK
}

install_icons() {  # $1 = pasta share/
  for png in "$ICONS"/openpedalboard-*.png; do
    size="$(basename "$png" .png)"; size="${size#openpedalboard-}"
    install -Dm644 "$png" "$1/icons/hicolor/${size}x${size}/apps/openpedalboard.png"
  done
}

# --- .tar.gz -----------------------------------------------------------------
tar -C "$DIST" -czf "$DIST/OpenPedalBoard-$VERSION-linux-x86_64.tar.gz" \
  --transform "s,^OpenPedalBoard,OpenPedalBoard-$VERSION," OpenPedalBoard
echo "ok: tar.gz"

# --- .deb --------------------------------------------------------------------
DEB="$WORK/deb"
mkdir -p "$DEB/opt" "$DEB/usr/bin" "$DEB/DEBIAN"
cp -a "$APP" "$DEB/opt/openpedalboard"
ln -s /opt/openpedalboard/openpedalboard "$DEB/usr/bin/openpedalboard"
desktop_file "openpedalboard" | install -Dm644 /dev/stdin "$DEB/usr/share/applications/$APP_ID.desktop"
install_icons "$DEB/usr/share"
SIZE_KB="$(du -sk "$DEB" | cut -f1)"
cat > "$DEB/DEBIAN/control" <<CTRL
Package: openpedalboard
Version: $VERSION
Section: sound
Priority: optional
Architecture: amd64
Installed-Size: $SIZE_KB
Depends: libc6 (>= 2.35), libegl1, libxkbcommon0, libfontconfig1
Recommends: pipewire-jack | jackd2, python3-lilv, liblilv-0-0
Suggests: swh-lv2, x42-plugins, guitarix-lv2
Maintainer: OpenPedalBoard contributors <noreply@github.com>
Homepage: https://github.com/alissonSCA/OpenPedalBoard
Description: Virtual pedalboard for guitar, bass, voice and keys
 Open source virtual pedalboard with amps, effects, NAM models, IRs,
 VST3 and LV2 plugins, presets and a tuner.
CTRL
dpkg-deb --root-owner-group -Zxz --build "$DEB" "$DIST/openpedalboard_${VERSION}_amd64.deb" >/dev/null
echo "ok: deb"

# --- AppImage ----------------------------------------------------------------
APPDIR="$WORK/OpenPedalBoard.AppDir"
mkdir -p "$APPDIR/usr/lib"
cp -a "$APP" "$APPDIR/usr/lib/openpedalboard"
cat > "$APPDIR/AppRun" <<'RUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/openpedalboard/openpedalboard" "$@"
RUN
chmod +x "$APPDIR/AppRun"
desktop_file "openpedalboard" > "$APPDIR/$APP_ID.desktop"
install -Dm644 "$APPDIR/$APP_ID.desktop" "$APPDIR/usr/share/applications/$APP_ID.desktop"
install_icons "$APPDIR/usr/share"
cp "$ICONS/openpedalboard-256.png" "$APPDIR/openpedalboard.png"
ln -s openpedalboard.png "$APPDIR/.DirIcon"

TOOL="${APPIMAGETOOL:-$WORK/appimagetool}"
if [ ! -x "$TOOL" ]; then
  curl -fsSL -o "$TOOL" \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x "$TOOL"
fi
# --appimage-extract-and-run: funciona mesmo sem FUSE (CI, containers).
ARCH=x86_64 "$TOOL" --appimage-extract-and-run --no-appstream "$APPDIR" \
  "$DIST/OpenPedalBoard-$VERSION-x86_64.AppImage"
echo "ok: AppImage"
ls -lh "$DIST"/*.AppImage "$DIST"/*.deb "$DIST"/*.tar.gz
