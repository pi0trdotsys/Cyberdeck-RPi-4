"""Spojnosc stosu copyparty: limity pod RAM/SD i brak otwartego dostepu do danych."""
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


def _sections(conf):
    out, name = {}, None
    for line in conf.splitlines():
        line = line.split("#", 1)[0].rstrip()
        m = re.fullmatch(r"\[(.+)\]", line.strip())
        if m:
            name = m.group(1)
            out[name] = []
        elif name and line.strip():
            out[name].append(line.strip())
    return out


@pytest.fixture(scope="module")
def services():
    return yaml.safe_load((DIR / "docker-compose.yml").read_text(encoding="utf-8"))["services"]


@pytest.fixture(scope="module")
def compose(services):
    return services["copyparty"]


@pytest.fixture(scope="module")
def conf():
    return (DIR / "cfg" / "copyparty.conf.example").read_text(encoding="utf-8")


def test_no_published_ports_and_shares_tailscale_netns(compose):
    assert "ports" not in compose
    assert compose["network_mode"] == "service:piterdrop-ts"


def test_sidecar_is_named_piterdrop(services):
    svc = services["piterdrop-ts"]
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


def test_web_dir_mounted_read_only(compose):
    assert any(v.startswith("./web:/w/app") and v.endswith(":ro") for v in compose["volumes"])


def test_volume_cap_below_tmpfs(compose, conf):
    drop = next(t for t in compose["tmpfs"] if t.startswith("/w/drop"))
    cap = re.search(r"vmaxb:\s*(\d+)m", conf)
    assert cap and int(cap.group(1)) < _size_mb(drop)


def test_data_volume_requires_login_and_hist_off_sd(conf):
    sec = _sections(conf)
    drop = "\n".join(sec["/drop"])
    assert not re.search(r":\s*\*", drop), "dane dostepne bez hasla"
    assert "rwmd: piotr" in drop and re.search(r"lifetime:\s*\d+", drop)
    assert "hist: /hist" in "\n".join(sec["global"])


def test_ram_writes_explicitly_allowed(conf):
    # Bez `wram` copyparty zdejmuje prawo zapisu z wolumenow bez prawdziwego dysku (tmpfs).
    assert "wram" in [l.split("#")[0].strip() for l in _sections(conf)["global"]]


def test_app_volume_is_static_only(conf):
    app = "\n".join(_sections(conf)["/"])
    assert "/w/app" in app and "h: *" in app      # tylko pobranie i index.html, bez listingu
    assert not re.search(r"\b(w|rw|rwmd|a|d)[a-z]*:\s*\*", app)   # nikt anonimowy nie pisze


def test_https_overlay_is_valid_and_opt_in():
    import json
    overlay = yaml.safe_load((DIR / "docker-compose.https.yml").read_text(encoding="utf-8"))
    env = overlay["services"]["piterdrop-ts"]["environment"]
    assert env["TS_SERVE_CONFIG"] == "/config/serve.json"
    cfg = json.loads((DIR / "serve.json").read_text(encoding="utf-8"))
    handlers = next(iter(cfg["Web"].values()))["Handlers"]
    assert handlers["/"]["Proxy"] == "http://127.0.0.1:3923"   # tylko lokalnie, bez Funnel
    assert "AllowFunnel" not in cfg


def test_real_config_and_data_not_committed():
    gi = (DIR.parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert "contrib/copyparty/cfg/copyparty.conf" in gi
