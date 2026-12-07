"""Wspolne stuby: testy stron nie moga zalezec od tailscale, sprzetu Pi ani sieci.
Fixture jest opt-in (nie autouse) - testy samych funkcji mesh/health/check_host
testuja prawdziwe implementacje i nie moga ich miec podmienionych."""

import pytest

import dashboard
import mesh


@pytest.fixture
def isolate_environment(monkeypatch):
    monkeypatch.setattr(mesh, "read_status", lambda runner=None, timeout=3: None)
    monkeypatch.setattr(mesh, "_cache", {"at": 0.0, "nodes": None, "key": None})
    monkeypatch.setattr(dashboard.health, "read_throttled", lambda *a, **k: 0)
    monkeypatch.setattr(dashboard.health, "readonly_root", lambda *a, **k: False)
