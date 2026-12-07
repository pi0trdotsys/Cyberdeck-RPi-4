"""Spojnosc stosu copyparty: limity pod RAM/SD i brak otwartego dostepu."""
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

DIR = Path(__file__).resolve().parent.parent / "contrib" / "copyparty"


def _size_mb(text):
    m = re.search(r"size=(\d+)([mg])", text)
    return int(m.group(1)) * (1024 if m.group(2) == "g" else 1)


def _mem_mb(text):
    m = re.fullmatch(r"(\d+)([mg])", str(text))
    return int(m.group(1)) * (1024 if m.group(2) == "g" else 1)


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load((DIR / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["copyparty"]


@pytest.fixture(scope="module")
def conf():
    return (DIR / "cfg" / "copyparty.conf.example").read_text(encoding="utf-8")


def test_no_published_ports_and_shares_tailscale_netns(compose):
    assert "ports" not in compose
    assert compose["network_mode"] == "service:piterdrop-ts"


def test_sidecar_is_named_piterdrop():
    svc = yaml.safe_load((DIR / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["piterdrop-ts"]
    assert svc["environment"]["TS_HOSTNAME"] == "piterdrop"
    assert "tskey" not in str(svc)


def test_share_and_index_live_in_ram(compose):
    tmpfs = " ".join(compose["tmpfs"])
    assert "/w/drop" in tmpfs and "/hist" in tmpfs


def test_tmpfs_fits_memory_limit(compose):
    total = sum(_size_mb(t) for t in compose["tmpfs"])
    assert total < _mem_mb(compose["mem_limit"])


def test_config_mounted_read_only(compose):
    assert any(v.endswith(":/cfg:ro") for v in compose["volumes"] if not v.startswith("#"))


def test_volume_cap_below_tmpfs(compose, conf):
    drop = next(t for t in compose["tmpfs"] if t.startswith("/w/drop"))
    cap = re.search(r"vmaxb:\s*(\d+)m", conf)
    assert cap and int(cap.group(1)) < _size_mb(drop)


def test_no_anonymous_access_and_hist_off_sd(conf):
    active = [l for l in conf.splitlines() if not l.lstrip().startswith("#")]
    text = "\n".join(active)
    assert not re.search(r"\b\w*:\s*\*", text), "dostep dla wszystkich"
    assert "hist: /hist" in text
    assert re.search(r"lifetime:\s*\d+", text)


def test_real_config_and_data_not_committed():
    gi = (DIR.parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert "contrib/copyparty/cfg/copyparty.conf" in gi
