"""Testy funkcji pomocniczych dashboardu (dashboard.py): bez Raspberry Pi, Dockera i Tailscale."""

import subprocess
from unittest import mock

import pytest
from rich.console import Console
from rich.rule import Rule
from rich.text import Text

import dashboard as dash


@pytest.fixture(autouse=True)
def clean_host_cache(isolate_environment):   # stuby srodowiska: tests/conftest.py
    dash._host_check_cache.clear()
    dash._page_problems.clear()
    yield
    dash._host_check_cache.clear()
    dash._page_problems.clear()


# ── rysowanie ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "values, expected",
    [
        ([0, 0, 0], "░░░"),
        ([1, 2, 4], "▒▓█"),
        ([4, 4], "██"),
        ([], None),
    ],
)
def test_hist_bar(values, expected):
    if expected is None:
        with pytest.raises(ValueError):  # max() pustej listy: dashboard zawsze ma 24 próbki
            dash.hist_bar(values)
    else:
        assert dash.hist_bar(values) == expected


def test_hist_bar_shared_scale_keeps_directions_comparable():
    assert dash.hist_bar([100], vmax=100) == "█"
    assert dash.hist_bar([100], vmax=10**9) == "░"


@pytest.mark.parametrize(
    "pct, color",
    [(0, "green"), (39.9, "green"), (40, "yellow"), (74.9, "yellow"), (75, "bold red"), (100, "bold red")],
)
def test_threshold_color(pct, color):
    assert dash.threshold_color(pct) == color


def test_threshold_color_custom_limits():
    assert dash.threshold_color(50, low=60, high=90) == "green"
    assert dash.threshold_color(95, low=60, high=90) == "bold red"


@pytest.mark.parametrize("pct, expected", [
    (0, "░░░░░░░░░░"),
    (50, "█████░░░░░"),
    (99, "█████████▓"),
    (100, "██████████"),
])
def test_bar_fills_proportionally(pct, expected):
    result = dash.bar(pct, width=10)
    assert result == expected
    assert len(result) == 10


def test_bar_marks_partial_boundary_cell():
    assert dash.bar(43, width=10) == "████▒░░░░░"
    assert dash.bar(45, width=10) == "████▓░░░░░"


def test_bar_uses_custom_characters():
    assert dash.bar(50, width=4, filled_char="#", empty_char=".") == "##.."


def test_big_lines_renders_five_equal_rows():
    rows = dash.big_lines("12 %", "green")
    assert len(rows) == 5
    assert {len(r.plain) for r in rows} == {1 + 4 * 4}  # indent + 4 znaki * (3 + odstęp)
    assert all(isinstance(r, Text) and r.style == "green" for r in rows)


def test_big_lines_is_case_insensitive_and_blank_for_unknown_glyphs():
    assert [r.plain for r in dash.big_lines("k", "x")] == [r.plain for r in dash.big_lines("K", "x")]
    unknown = dash.big_lines("?", "x")
    assert all(r.plain.strip() == "" for r in unknown)


def test_raspberry_rows_match_pattern_width():
    for idx, (pattern, _) in enumerate(dash.RASPBERRY_PATTERN):
        row = dash.raspberry_row(idx)
        assert len(row.plain) == len(pattern)
        assert "#" not in row.plain and "." not in row.plain  # zamienione na bloki


def test_compose_truncates_left_column_and_appends_art():
    left = Text("x" * 80)
    art = Text("ART")
    row = dash.compose(left, art, left_width=43)
    assert len(row.plain) == 43 + 3
    assert row.plain.endswith("ART")


def test_pad_rows_pads_to_target_height():
    rows = dash.pad_rows([Text("a"), Text("b")])
    assert len(rows) == dash.CONTENT_ROWS
    assert rows[0].plain == "a" and rows[-1].plain == ""


def test_pad_rows_truncates_wide_rows_and_extra_rows():
    wide = Text("w" * (dash.CONTENT_WIDTH + 30))
    rows = dash.pad_rows([wide] * (dash.CONTENT_ROWS + 5))
    assert len(rows) == dash.CONTENT_ROWS
    assert all(len(r.plain) == dash.CONTENT_WIDTH for r in rows)


def test_pad_rows_keeps_non_text_renderables_untouched():
    marker = object()
    assert dash.pad_rows([marker], target=2)[0] is marker


# ── polecenia systemowe (podmienione run) ───────────────────────────────────
def test_run_returns_stripped_output(monkeypatch):
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "  hello\n")
    assert dash.run("anything") == "hello"


def test_run_swallows_errors(monkeypatch):
    def boom(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "cmd")

    monkeypatch.setattr(subprocess, "check_output", boom)
    assert dash.run("anything") == ""


def test_get_docker_containers_parses_tab_separated_rows(monkeypatch):
    monkeypatch.setattr(
        subprocess, "check_output",
        lambda *a, **k: "web\tUp 2 hours\ndb\tExited (0) 3 days ago\nbroken line")
    assert dash.get_docker_containers() == [("web", "Up 2 hours"), ("db", "Exited (0) 3 days ago")]


def test_get_docker_containers_none_when_docker_unavailable(monkeypatch):
    def boom(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "docker")

    monkeypatch.setattr(subprocess, "check_output", boom)
    assert dash.get_docker_containers() is None


def test_get_docker_containers_none_when_docker_missing(monkeypatch):
    def boom(*args, **kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(subprocess, "check_output", boom)
    assert dash.get_docker_containers() is None


@pytest.mark.parametrize(
    "status, expected",
    [
        ("Up 2 hours (healthy)", ("UP +", "green")),
        ("Up 2 hours (unhealthy)", ("SICK", "bold red")),
        ("Up 3 minutes", ("UP", "green")),
        ("Exited (0) 3 days ago", ("EXIT 0", "bold red")),
        ("Restarting (1) 5 seconds ago", ("RST", "yellow")),
        ("Paused", ("PAUSE", "yellow")),
        ("Created", ("NEW", "yellow")),
        ("Dead", ("DEAD", "bold red")),
    ],
)
def test_docker_status_short_codes(status, expected):
    assert dash.docker_status(status) == expected


@pytest.mark.parametrize("output, expected", [("192.168.1.5 10.0.0.1 ", "192.168.1.5"), ("", "?")])
def test_get_local_ip(monkeypatch, output, expected):
    monkeypatch.setattr(dash, "run", lambda cmd: output.strip())
    assert dash.get_local_ip() == expected


@pytest.mark.parametrize("output, expected", [("100.64.0.1\nfd7a::1", "100.64.0.1"), ("", "-")])
def test_get_tailscale_ip(monkeypatch, output, expected):
    monkeypatch.setattr(dash, "run", lambda cmd: output)
    assert dash.get_tailscale_ip() == expected


# ── odczyty z /sys i /etc ───────────────────────────────────────────────────
def test_get_cpu_temp_converts_millidegrees():
    with mock.patch("builtins.open", mock.mock_open(read_data="51234\n")):
        assert dash.get_cpu_temp() == pytest.approx(51.234)


@pytest.mark.parametrize("failure", [OSError("no such file"), None])
def test_get_cpu_temp_returns_none_on_error(failure):
    opener = mock.mock_open(read_data="not-a-number")
    if failure:
        opener.side_effect = failure
    with mock.patch("builtins.open", opener):
        assert dash.get_cpu_temp() is None


def test_get_os_release_strips_gnu_linux_prefix():
    data = 'NAME="Debian GNU/Linux"\nPRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nID=debian\n'
    with mock.patch("builtins.open", mock.mock_open(read_data=data)):
        assert dash.get_os_release() == "Debian 12 (bookworm)"


def test_get_os_release_unknown_when_file_missing():
    with mock.patch("builtins.open", side_effect=FileNotFoundError):
        assert dash.get_os_release() == "Unknown"


# ── check_host: ping i cache ────────────────────────────────────────────────
PING_OK = "64 bytes from server: icmp_seq=1 ttl=64 time=12.7 ms"


def test_mesh_nodes_have_name_and_tailscale_ip():
    for name, address in dash.MESH_NODES:
        assert name
        assert address.startswith("100.")


def test_check_host_online(monkeypatch):
    monkeypatch.setattr(dash, "run", lambda cmd: PING_OK)
    assert dash.check_host("server") == ("online 13ms", "green")


def test_check_host_offline(monkeypatch):
    monkeypatch.setattr(dash, "run", lambda cmd: "")
    assert dash.check_host("server") == ("offline", "bold red")


def test_check_host_caches_result_per_host(monkeypatch):
    calls = []
    monkeypatch.setattr(dash, "run", lambda cmd: calls.append(cmd) or PING_OK)
    dash.check_host("a")
    dash.check_host("a")
    dash.check_host("b")
    assert len(calls) == 2


def test_check_host_refreshes_after_cache_expires(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(dash.time, "time", lambda: clock["now"])
    outputs = iter([PING_OK, ""])
    monkeypatch.setattr(dash, "run", lambda cmd: next(outputs))
    assert dash.check_host("a")[0] == "online 13ms"
    clock["now"] += 5
    assert dash.check_host("a")[0] == "online 13ms"  # nadal z cache
    clock["now"] += 10
    assert dash.check_host("a") == ("offline", "bold red")


# ── ramka i budzet wierszy ──────────────────────────────────────────────────
def test_header_text_has_exact_width_and_content():
    header = dash.header_text("raspberrypi4", "SYSTEM", "Mo 07.12 14:05")
    assert len(header.plain) == dash.CONTENT_WIDTH
    assert header.plain.startswith(" raspberrypi4")
    assert header.plain.endswith("14:05 ")


def test_header_text_truncates_long_hostname():
    header = dash.header_text("x" * 100, "SYSTEM", "Mo 07.12 14:05")
    assert len(header.plain) == dash.CONTENT_WIDTH
    assert header.plain.endswith("14:05 ")


def test_page_tabs_marks_only_active_page():
    tabs = dash.page_tabs(1)
    assert tabs.plain.count("█") == 1
    for name in ("SYS", "DOC", "NET"):
        assert name in tabs.plain


def test_page_tabs_marks_manual_mode():
    tabs = dash.page_tabs(0, manual=True)
    assert "♦" in tabs.plain
    assert "█" not in tabs.plain


def test_glitch_text_replaces_glyphs_but_not_spaces():
    result = dash.glitch_text("A B C")
    assert len(result) == 5
    assert result[1] == " " and result[3] == " "


def test_header_text_glitch_keeps_width():
    header = dash.header_text("rpi", "SYSTEM", "Mo 07.12 14:05", glitch=True)
    assert len(header.plain) == dash.CONTENT_WIDTH


def test_alert_row_is_rule_without_alerts():
    assert isinstance(dash.alert_row([]), Rule)


def test_alert_row_shows_banner_with_alerts():
    row = dash.alert_row(["CPU 94%", "TEMP 81C"])
    assert isinstance(row, Text)
    assert row.plain == " !! CPU 94%  TEMP 81C !!"
    assert row.style == "black on red"


def test_crt_off_frames_collapse_to_blank():
    frames = dash.crt_off_frames(dash.build_frame(0))
    assert len(frames) >= 3
    assert frames[-1][1] == 0                    # ostatnia klatka bez opoznienia
    assert all(delay > 0 for _, delay in frames[:-1])
    console = Console(width=60, height=20, color_system=None)
    with console.capture() as cap:
        console.print(frames[-1][0])
    assert cap.get().strip() == ""


def test_every_page_keeps_content_height(monkeypatch):
    monkeypatch.setattr(dash, "check_host", lambda host: ("online 1ms", "green"))
    monkeypatch.setattr(dash, "get_local_ip", lambda: "192.168.1.5")
    monkeypatch.setattr(dash, "get_tailscale_ip", lambda: "100.64.0.1")
    monkeypatch.setattr(dash, "get_docker_containers", lambda: [("web", "Up 2 hours")])
    for builder in (dash.page_system, dash.page_docker, dash.page_net):
        assert len(builder()) == dash.CONTENT_ROWS


# ── nowe zrodla danych i stany ──────────────────────────────────────────────
class _FakeProc:
    def __init__(self, info):
        self.info = info


def test_get_top_processes_sorts_by_cpu_and_limits(monkeypatch):
    procs = [
        _FakeProc({"name": "a", "cpu_percent": 5, "memory_percent": 1}),
        _FakeProc({"name": "b", "cpu_percent": 50, "memory_percent": 2}),
        _FakeProc({"name": "c", "cpu_percent": 20, "memory_percent": 3}),
    ]
    monkeypatch.setattr(dash.psutil, "process_iter", lambda fields: procs)
    assert dash.get_top_processes(2) == [("b", 50, 2), ("c", 20, 3)]


WIRELESS = """\
Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE
 face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22
 wlan0: 0000   54.  -56.  -256        0      0      0      0      0        0
"""


def test_get_wifi_signal_parses_level():
    with mock.patch("builtins.open", mock.mock_open(read_data=WIRELESS)):
        assert dash.get_wifi_signal() == ("wlan0", -56.0)


def test_get_wifi_signal_none_without_interface():
    with mock.patch("builtins.open", side_effect=FileNotFoundError):
        assert dash.get_wifi_signal() is None


def test_no_signal_rows_fit_content_width():
    for row in dash.no_signal_rows():
        if isinstance(row, Text):
            assert len(row.plain) <= dash.CONTENT_WIDTH


def test_docker_page_shows_no_signal_without_daemon(monkeypatch):
    monkeypatch.setattr(dash, "get_docker_containers", lambda: None)
    rows = dash.page_docker()
    assert len(rows) == dash.CONTENT_ROWS
    assert any("daemon unreachable" in row.plain
               for row in rows if isinstance(row, Text))


def test_page_tabs_marks_problem_page():
    tabs = dash.page_tabs(0, problems={1: ["DOCKER"]})
    assert "!" in tabs.plain


def test_header_text_alert_badge_keeps_width():
    header = dash.header_text("rpi", "SYSTEM", "Mo 07.12 14:05", alert="TEMP 81C")
    assert len(header.plain) == dash.CONTENT_WIDTH
    assert "!!TEMP 81C" in header.plain


def test_apply_reticle_marks_cell_on_content_row():
    rows = [Text(""), Text(""), Text("A" * dash.CONTENT_WIDTH)] + [Text("")] * 13
    out = dash.apply_reticle(rows, 12, 5)     # kolumna 12, wiersz ekranu 5
    assert out[2].plain == "A" * 10 + "+" + "A" * (dash.CONTENT_WIDTH - 11)


def test_apply_reticle_ignores_non_text_rows():
    rows = [Rule()] * dash.CONTENT_ROWS
    assert dash.apply_reticle(rows, 10, 5) == rows


# ── mesh z tailscale i alarmy sprzetowe na stronach ─────────────────────────
def _plain(rows):
    out = []
    for row in rows:
        out.append(row.plain if isinstance(row, Text) else "")
    return "\n".join(out)


def test_mesh_row_skips_ping_for_offline_nodes(monkeypatch):
    def boom(host):
        raise AssertionError("offline nie jest pingowany")

    monkeypatch.setattr(dash, "check_host", boom)
    node = dash.meshlib.Node("yoga11e", "100.115.56.43", False, False, "", 3.2)
    assert dash.mesh_row(node) == ("yoga11e", "100.115.56.43", "offline 3d", "bold red")


def test_mesh_row_adds_connection_kind(monkeypatch):
    monkeypatch.setattr(dash, "check_host", lambda host: ("online 13ms", "green"))
    node = dash.meshlib.Node
    assert dash.mesh_row(node("a", "100.1.1.1", True, True, "", None))[2] == "online 13ms direct"
    assert dash.mesh_row(node("a", "100.1.1.1", True, False, "waw", None))[2] == "online 13ms relay waw"
    assert dash.mesh_row(node("a", "100.1.1.1", None, False, "", None))[2] == "online 13ms"


def test_page_net_shows_discovered_nodes_and_flags_all_offline(monkeypatch):
    Node = dash.meshlib.Node
    monkeypatch.setattr(dash, "get_local_ip", lambda: "192.168.1.5")
    monkeypatch.setattr(dash, "get_tailscale_ip", lambda: "100.64.0.1")
    monkeypatch.setattr(dash, "check_host", lambda host: ("online 9ms", "green"))
    monkeypatch.setattr(dash.meshlib, "get_nodes", lambda cfg: (
        [Node("alpha", "100.0.0.1", True, True, "", None)], "tailscale"))
    rows = dash.page_net()
    assert len(rows) == dash.CONTENT_ROWS
    assert "alpha" in _plain(rows) and "static" not in _plain(rows)
    assert dash._page_problems[2] == []

    monkeypatch.setattr(dash.meshlib, "get_nodes", lambda cfg: (
        [Node("alpha", "100.0.0.1", False, False, "", 1.0)], "static"))
    rows = dash.page_net()
    assert "static" in _plain(rows) and "offline 1d" in _plain(rows)
    assert dash._page_problems[2] == ["MESH"]


def test_page_system_surfaces_hardware_alerts_and_notes(monkeypatch):
    monkeypatch.setattr(dash.health, "collect", lambda: (["UNDERVOLT", "RO-FS"], []))
    rows = dash.page_system()
    assert len(rows) == dash.CONTENT_ROWS
    assert "UNDERVOLT" in _plain(rows) and "RO-FS" in _plain(rows)
    assert dash._page_problems[0][-2:] == ["UNDERVOLT", "RO-FS"]

    monkeypatch.setattr(dash.health, "collect", lambda: ([], ["UV", "THR"]))
    rows = dash.page_system()
    assert "since boot: UV THR" in _plain(rows)
    assert not any(a in ("UV", "THR") for a in dash._page_problems[0])   # to nie alarm


def test_thresholds_come_from_config():
    assert dash.THRESHOLDS["cpu"] == tuple(dash.CFG["thresholds"]["cpu"])


def test_mesh_rows_fit_content_width_without_truncation(monkeypatch):
    Node = dash.meshlib.Node
    monkeypatch.setattr(dash, "check_host", lambda host: ("online 123ms", "green"))
    monkeypatch.setattr(dash.meshlib, "get_nodes", lambda cfg: (
        [Node("orangepipc2", "100.105.75.9", True, False, "waw", None)], "tailscale"))
    plain = _plain(dash.page_net())
    assert "online 123ms relay waw" in plain                      # najdluzszy tekst, nic nie obciete
    assert all(len(line) <= dash.CONTENT_WIDTH for line in plain.splitlines())


def test_check_host_parses_windows_and_linux_ping_output(monkeypatch):
    for output, expected in (("Reply from 1.2.3.4: bytes=32 time=64ms TTL=63", "online 64ms"),
                             ("Reply from 1.2.3.4: bytes=32 time<1ms TTL=128", "online 1ms"),
                             (PING_OK, "online 13ms")):
        dash._host_check_cache.clear()
        monkeypatch.setattr(dash, "run", lambda cmd, out=output: out)
        assert dash.check_host("x")[0] == expected
