#!/usr/bin/env bash
# Cria a imagem de disco do macOS a partir de dist/OpenPedalBoard.app (PyInstaller).
# Uso: packaging/macos/build-dmg.sh <versão>
# Saída: dist/OpenPedalBoard-<versão>-macos-<arch>.dmg
set -euo pipefail

VERSION="${1:-0.2.0}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP="$ROOT/dist/OpenPedalBoard.app"
ARCH="$(uname -m)"
[ -d "$APP" ] || { echo "Rode o PyInstaller antes (dist/OpenPedalBoard.app)"; exit 1; }

# Assinatura ad-hoc: sem ela o macOS Apple Silicon nem abre o app.
codesign --force --deep --sign - "$APP"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "OpenPedalBoard $VERSION" -srcfolder "$STAGE" -ov -format UDZO \
  "$ROOT/dist/OpenPedalBoard-$VERSION-macos-$ARCH.dmg"
