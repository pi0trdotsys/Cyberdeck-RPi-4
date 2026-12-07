"""PiterDrop (PWA nad copyparty): kompletnosc plikow, manifest, powloka service workera."""
import json
import re
import struct
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parent.parent / "contrib" / "copyparty" / "web"


def _png_size(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


@pytest.fixture(scope="module")
def manifest():
    return json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))


def test_manifest_is_installable(manifest):
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/" and manifest["scope"] == "/"
    sizes = {i["sizes"] for i in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(i.get("purpose") == "maskable" for i in manifest["icons"])


def test_manifest_icons_exist_with_declared_size(manifest):
    for icon in manifest["icons"]:
        path = WEB / icon["src"]
        assert path.is_file(), icon["src"]
        if icon["type"] == "image/png":
            w, h = _png_size(path)
            assert f"{w}x{h}" == icon["sizes"], icon["src"]


def test_share_target_posts_files_to_service_worker(manifest):
    st = manifest["share_target"]
    assert st["method"] == "POST" and st["enctype"] == "multipart/form-data"
    assert st["action"] == "/share"
    assert "/share" in (WEB / "sw.js").read_text(encoding="utf-8")   # SW przechwytuje ten adres


def test_index_references_existing_files():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for ref in re.findall(r'(?:src|href)="([^"#?]+)"', html):
        assert (WEB / ref).is_file(), ref


def test_service_worker_shell_exists_and_skips_data():
    sw = (WEB / "sw.js").read_text(encoding="utf-8")
    shell = re.search(r"const SHELL = \[(.*?)\]", sw, re.S).group(1)
    for ref in re.findall(r'"([^"]+)"', shell):
        assert ref == "./" or (WEB / ref).is_file(), ref
    assert "/drop" in sw   # dane nigdy z cache (komentarz + brak /drop w SHELL)
    assert "/drop" not in shell


def test_app_never_puts_names_into_innerhtml():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js


def test_app_sanitizes_reserved_characters():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    assert '[<>:"|?*' in js


def test_no_control_characters_in_sources():
    for p in WEB.glob("*.js"):
        assert not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", p.read_text(encoding="utf-8")), p.name
