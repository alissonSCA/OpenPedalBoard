# Packaging

OpenPedalBoard is frozen with [PyInstaller](https://pyinstaller.org) into a folder with
Python, Qt, `pedalboard` and PortAudio inside, and that folder is wrapped in the native
installer of each system.

| System | Output | Tool |
|---|---|---|
| Linux | `.AppImage`, `.deb`, `.tar.gz` | `linux/build-linux.sh` (appimagetool, dpkg-deb) |
| Windows | `*-windows-x64-setup.exe` | `windows/openpedalboard.iss` (Inno Setup 6) |
| macOS | `*.dmg` | `macos/build-dmg.sh` (hdiutil) |

## Automatic (GitHub Actions)

`.github/workflows/release.yml` builds everything on Linux, Windows and macOS.

- **Publish a release:** push a tag, e.g. `git tag v0.1.0 && git push origin v0.1.0`.
  The installers are attached to a new GitHub Release for that tag.
- **Just build:** Actions → *installers* → *Run workflow*. The files are kept as the
  run's artifacts.

## By hand

Each system has to be built on that system. From the repository root:

```bash
pip install . pyinstaller pillow
python packaging/make_icons.py
pyinstaller --noconfirm packaging/openpedalboard.spec
```

Then:

```bash
# Linux (needs libportaudio2 installed so it gets bundled)
bash packaging/linux/build-linux.sh 0.1.0

# macOS
bash packaging/macos/build-dmg.sh 0.1.0
```

```bat
:: Windows
iscc /DAppVersion=0.1.0 packaging\windows\openpedalboard.iss
```

Everything ends up in `dist/`.
