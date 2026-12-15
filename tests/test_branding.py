import pytest

from openpedalboard import branding


def test_icons_exist_with_right_size_and_transparent_corners():
    Image = pytest.importorskip("PIL.Image")
    for size, path in branding.icon_files().items():
        with Image.open(path) as im:
            assert im.size == (size, size)
            assert im.mode == "RGBA"
            assert im.getpixel((0, 0))[3] == 0  # cantos transparentes


def test_desktop_entry_fields():
    text = branding.desktop_entry("/opt/venv/bin/openpedalboard-gui")
    assert text.startswith("[Desktop Entry]\n")
    assert "Exec=/opt/venv/bin/openpedalboard-gui\n" in text
    assert f"Icon={branding.ICON_NAME}\n" in text
    assert "Categories=AudioVideo;Audio;Music;\n" in text


def test_exec_quoting():
    assert branding._quote("/a/b") == "/a/b"
    assert branding._quote("/my dir/b") == '"/my dir/b"'


def test_install_and_uninstall(tmp_path):
    written = branding.install_desktop(tmp_path)
    entry = tmp_path / "applications" / f"{branding.APP_ID}.desktop"
    assert entry in written and entry.exists()
    for s in branding.ICON_SIZES:
        assert (tmp_path / "icons/hicolor" / f"{s}x{s}" / "apps/openpedalboard.png").exists()
    removed = branding.uninstall_desktop(tmp_path)
    assert len(removed) == len(branding.ICON_SIZES) + 1
    assert not entry.exists()


def test_ensure_desktop_entry(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENPEDALBOARD_NO_DESKTOP", raising=False)
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "sistema"))
    monkeypatch.setattr(branding.sys, "platform", "linux")
    assert branding.ensure_desktop_entry(tmp_path) is True
    assert branding.ensure_desktop_entry(tmp_path) is False  # já está em dia
    entry = tmp_path / "applications" / f"{branding.APP_ID}.desktop"
    entry.write_text("[Desktop Entry]\nExec=/caminho/antigo\n")
    assert branding.ensure_desktop_entry(tmp_path) is True  # venv mudou: reescreve
    assert "Exec=/caminho/antigo" not in entry.read_text()


def test_ensure_desktop_entry_opt_out(tmp_path, monkeypatch):
    monkeypatch.setattr(branding.sys, "platform", "linux")
    monkeypatch.setenv("OPENPEDALBOARD_NO_DESKTOP", "1")
    assert branding.ensure_desktop_entry(tmp_path) is False
    assert not (tmp_path / "applications").exists()


def test_exec_uses_appimage_path(monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/home/eu/Apps/OpenPedalBoard x86_64.AppImage")
    assert branding._exec_command() == '"/home/eu/Apps/OpenPedalBoard x86_64.AppImage"'


def test_ensure_desktop_entry_skips_when_installed_by_package(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENPEDALBOARD_NO_DESKTOP", raising=False)
    monkeypatch.setattr(branding.sys, "platform", "linux")
    system = tmp_path / "usr-share"
    (system / "applications").mkdir(parents=True)
    (system / "applications" / f"{branding.APP_ID}.desktop").write_text("[Desktop Entry]\n")
    monkeypatch.setenv("XDG_DATA_DIRS", str(system))
    user = tmp_path / "user"
    assert branding.ensure_desktop_entry(user) is False
    assert not (user / "applications").exists()
