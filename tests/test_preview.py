"""Testy preview.py - podglad stron bez Raspberry Pi."""

import re

import pytest

import dashboard
import preview


@pytest.fixture(autouse=True)
def stub_environment(isolate_environment, monkeypatch):
    # Ping po adresie 100.x = realne czekanie na timeout poza tailnetem.
    monkeypatch.setattr(dashboard, "check_host", lambda host: ("online 1ms", "green"))
    yield


def test_resolve_page_by_name_and_number():
    assert preview.resolve_page("net") == 2
    assert preview.resolve_page("NET") == 2
    assert preview.resolve_page("0") == 0
    for bad in ("nope", "9", "-1"):
        with pytest.raises(ValueError):
            preview.resolve_page(bad)


def test_every_page_renders_exactly_on_screen_budget():
    for idx in range(len(dashboard.PAGES)):
        console = preview.render(idx, record=False)
        text = re.sub(r"\x1b\[[0-9;]*m", "", console.file.getvalue())   # bez kodow kolorow
        lines = text.splitlines()
        assert len(lines) == preview.HEIGHT          # nic nie zawija sie i nie ucieka
        assert all(len(line) <= preview.WIDTH for line in lines)


def test_export_svg_and_cli(tmp_path, capsys):
    assert preview.export_svg(0).lstrip().startswith("<svg")
    prefix = str(tmp_path / "shot")
    assert preview.main(["--svg", prefix, "--page", "net"]) == 0
    assert (tmp_path / "shot-net.svg").read_text(encoding="utf-8").startswith("<svg")
    assert preview.main(["--page", "system"]) == 0
    assert "QTECHCORE" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        preview.main(["--page", "nope"])
