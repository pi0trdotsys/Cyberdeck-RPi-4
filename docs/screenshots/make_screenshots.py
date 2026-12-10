"""Zrzuty dashboardu z danymi demo (bez danych z tego PC).

    python docs/screenshots/make_screenshots.py docs/screenshots/dashboard

Wymaga Pillow i czcionki DejaVu Sans Mono (sciezki nizej, Windows).
"""
import os, sys, time, platform
from types import SimpleNamespace as NS
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import dashboard as d, preview, mesh

platform.node = lambda: "raspberrypi4"
d.psutil.boot_time = lambda: time.time() - (3*86400 + 4*3600 + 17*60)
d.get_local_ip = lambda: "192.168.1.42"
d.get_tailscale_ip = lambda: "100.88.12.7"
d.get_wifi_signal = lambda: ("wlan0", -52.0)
d.get_docker_containers = lambda: [
    ("piterdrop-ts", "Up 2 days (healthy)"), ("copyparty", "Up 2 days (healthy)"),
    ("adguard", "Up 3 days"), ("uptime-kuma", "Up 3 days (healthy)"),
    ("ntfy", "Up 3 days"), ("watchtower", "Exited (0) 5 hours ago")]
d.get_top_processes = lambda limit=3: [("python3", 14.0, 2.1), ("dockerd", 6.0, 3.0), ("tailscaled", 2.0, 1.0)]
d.system_snapshot = lambda refresh=True: dict(
    per_cpu=[31, 22, 18, 40], cpu_avg=27.75,
    mem=NS(percent=46.0, used=0.92e9), swap=NS(percent=3.0),
    disk=NS(percent=41.0, used=5.9e9, total=14.5e9),
    load1=0.64, temp=52.0, hw_alerts=[], hw_notes=[],
    os_release="Debian 13 (trixie)")
N = mesh.Node
mesh.get_nodes = lambda cfg, **k: ([N("server","100.99.31.61",True,True,"",None),
    N("yoga11e","100.64.0.21",True,False,"waw",None),
    N("orangepipc2","100.64.0.33",False,False,"",2)], "tailscale")
d.check_host = lambda host, cache_seconds=8: {"100.99.31.61":("online 9ms","green"),
    "100.64.0.21":("online 38ms","green")}.get(host, ("offline","bold red"))
import math
class _Drop:                                   # skrzynka PiterDrop z danymi demo
    def get(self):
        now = time.time()
        return {"n": 8, "b": 212 * 1024 * 1024, "parts": 1, "old": now - 3.2 * 3600,
                "new": now - 4 * 60, "name": "IMG_2041.jpg"}
d.DROP = _Drop()
d.check_host = lambda host, cache_seconds=8: ("online 8ms", "green")
for k in range(52):                            # ~2,6 h historii: temp, cpu, mem, zapisy na SD
    d.HISTORY.samples.append({"t": 1000 + 180 * k,
        "temp": 46 + 9 * math.sin(k / 8) + (7 if 30 < k < 38 else 0),
        "cpu": 14 + 12 * abs(math.sin(k / 5)) + (45 if 30 < k < 36 else 0),
        "mem": 44 + 0.12 * k, "sd": k * 1_200_000 + (k % 7) * 400_000})
d.psutil.disk_usage = lambda path: NS(percent=41.0, used=5.9e9, total=14.5e9)
d.psutil.virtual_memory = lambda: NS(percent=46.0, used=0.92e9, available=1.0e9)
d.disk_counters = lambda: {"mmcblk0": NS(write_bytes=3_400_000_000)}
d._net_down_hist.clear(); d._net_up_hist.clear()
for i in range(d.HIST_LEN):
    d._net_down_hist.append(900e3*(0.5+0.5*math.sin(i/5))*(1 if i%11 else 2.2))
    d._net_up_hist.append(120e3*(0.5+0.5*math.sin(i/3+1)))
d._net_rates.update(down=1.24e6, up=186e3)
out = sys.argv[1]

# --- PNG (PIL, DejaVu Sans Mono) ---
from PIL import Image, ImageDraw, ImageFont
from rich.terminal_theme import SVG_EXPORT_THEME as TH
FS = 30
reg = ImageFont.truetype(r"C:\Windows\Fonts\DejaVuSansMono.ttf", FS)
bold = ImageFont.truetype(r"C:\Windows\Fonts\DejaVuSansMono-Bold.ttf", FS)
cw = round(reg.getlength("█")); ch = round(FS * 1.25); PAD = 36
def png(i, path):
    con = preview.render(i)
    img = Image.new("RGB", (60*cw + 2*PAD, 20*ch + 2*PAD), (12, 14, 12))
    dr = ImageDraw.Draw(img); x = y = 0
    for seg in con._record_buffer:
        st = seg.style
        for c in seg.text:
            if c == "\n": x = 0; y += 1; continue
            col = TH.foreground_color.triplet.rgb if False else (197, 200, 198)
            if st and st.color: 
                t = st.color.get_truecolor(TH); col = (t.red, t.green, t.blue)
            if st and st.dim: col = tuple(int(v*.7) for v in col)
            dr.text((PAD + x*cw, PAD + y*ch), c, font=bold if st and st.bold else reg, fill=col)
            x += 1
    img.save(path)
for i in range(len(d.PAGES)):
    png(i, f"{out}-{preview.page_names()[i]}.png")
