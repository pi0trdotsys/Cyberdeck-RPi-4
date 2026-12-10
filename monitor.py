"""monitor.py - powiadomienia o alertach dashboardu (ntfy), z histereza i cooldownem.

Ekran widzisz tylko, gdy stoisz obok. AlertNotifier dostaje co tick liste aktualnych alertow
(te same napisy, ktore dashboard pokazuje w czerwonym banerze) i wysyla wiadomosc dopiero, gdy:
  * alert trwa `confirm` kolejnych ticków (chwilowy skok CPU nie dzwoni),
  * od poprzedniego powiadomienia o tym samym alercie minal `cooldown` (brak migotania),
a "rozwiazane" dopiero po `clear` ticków bez alertu.
"""

import threading
import time
import urllib.request


def alert_key(text):
    """'CPU 93%' -> 'CPU': wartosc sie zmienia, alert pozostaje tym samym alertem."""
    parts = str(text).split()
    return parts[0] if parts else ""


class AlertNotifier:
    def __init__(self, send, confirm=3, clear=3, cooldown=900.0, clock=time.time):
        self.send, self.confirm, self.clear = send, max(int(confirm), 1), max(int(clear), 1)
        self.cooldown, self.clock = cooldown, clock
        self.active = {}      # klucz -> ostatni tekst (powiadomiony, trwa)
        self._streak = {}     # klucz -> kolejne ticki z alertem
        self._gone = {}       # klucz -> kolejne ticki bez alertu (dla aktywnych)
        self._last_sent = {}  # klucz -> czas ostatniego powiadomienia

    def update(self, alerts):
        """Przetwarza liste alertow tego ticka; zwraca liste zdarzen ('alert'|'resolved', tekst)."""
        now = self.clock()
        current = {}
        for text in alerts:
            key = alert_key(text)
            if key:
                current[key] = text
        events = []
        for key, text in current.items():
            self._gone.pop(key, None)
            self._streak[key] = self._streak.get(key, 0) + 1
            if key in self.active:
                self.active[key] = text
            elif (self._streak[key] >= self.confirm
                    and now - self._last_sent.get(key, float("-inf")) >= self.cooldown):
                self.active[key] = text
                self._last_sent[key] = now
                events.append(("alert", text))
        for key in list(self._streak):
            if key not in current:
                del self._streak[key]
        for key in list(self.active):
            if key in current:
                continue
            self._gone[key] = self._gone.get(key, 0) + 1
            if self._gone[key] >= self.clear:
                events.append(("resolved", self.active.pop(key)))
                self._gone.pop(key, None)
                self._last_sent[key] = now   # po rozwiazaniu tez obowiazuje cooldown (anty-migotanie)
        for kind, text in events:
            self.send(kind, text)
        return events


def make_ntfy_sender(url, topic, host="cyberdeck", token="", timeout=4, opener=None):
    """Zwraca send(kind, text): POST na {url}/{topic}; wysylka w watku, bledy sieci sa ciche."""
    target = url.rstrip("/") + "/" + topic.strip("/")
    opener = opener or urllib.request.urlopen

    def deliver(kind, text):
        headers = {
            "Title": f"{host}: {'ALERT' if kind == 'alert' else 'OK'}",
            "Priority": "high" if kind == "alert" else "default",
            "Tags": "rotating_light" if kind == "alert" else "white_check_mark",
        }
        if token:
            headers["Authorization"] = "Bearer " + token
        body = (text if kind == "alert" else f"{text} - wrocilo do normy").encode("utf-8")
        try:
            opener(urllib.request.Request(target, data=body, headers=headers, method="POST"),
                   timeout=timeout)
        except Exception:
            pass

    def send(kind, text):
        threading.Thread(target=deliver, args=(kind, text), daemon=True).start()

    send.deliver = deliver          # do testow: synchronicznie, bez watku
    send.target = target
    return send
