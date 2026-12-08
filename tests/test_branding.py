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
