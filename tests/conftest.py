"""Wspolne stuby: testy stron nie moga zalezec od tailscale, sprzetu Pi ani sieci.
Fixture jest opt-in (nie autouse) - testy samych funkcji mesh/health/check_host
testuja prawdziwe implementacje i nie moga ich miec podmienionych."""

import pytest

import dashboard
import mesh
import stats


class FakePoller:
    """Zamiennik stats.Poller w testach: get() zwraca ustawiona wartosc."""

    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value


@pytest.fixture
def isolate_environment(monkeypatch):
    monkeypatch.setattr(mesh, "read_status", lambda runner=None, timeout=3: None)
    monkeypatch.setattr(mesh, "_cache", {"at": 0.0, "nodes": None, "key": None})
    monkeypatch.setattr(dashboard.health, "read_throttled", lambda *a, **k: 0)
    monkeypatch.setattr(dashboard.health, "readonly_root", lambda *a, **k: False)
    # DROP: bez docker exec i watkow w tle; wartosc ustawia test przez isolate_environment.drop
    monkeypatch.setattr(dashboard, "DROP", FakePoller())
    monkeypatch.setattr(dashboard, "HISTORY", stats.History(interval=60, first_after=60))
    monkeypatch.setattr(dashboard, "NOTIFIER", None)
