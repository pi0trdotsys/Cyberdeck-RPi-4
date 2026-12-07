"use strict";
/* PiterDrop - interfejs w stylu AirDrop nad copyparty.
 * Dane leza w wolumenie /drop (RAM). Wysylanie: porcje 4 MiB przez PUT ?apnd do pliku
 * <id>.pdpart; po zerwaniu polaczenia wznawiamy od rozmiaru, ktory ma serwer, a na koncu
 * zmieniamy nazwe na wlasciwa (?move). Nazwy plikow trafiaja do DOM wylacznie jako tekst. */
(() => {
  const API = "/drop/";
  const CHUNK = 4 * 1024 * 1024;
  const PART = ".pdpart";
  const $ = (id) => document.getElementById(id);

  let files = [];
  let known = null;            // Set nazw widzianych w liscie (null = pierwsze ladowanie)
  let lifetime = 172800;
  let loggedIn = false;
  let working = false;
  const pending = [];
  let total = 0, sent = 0;     // postep calej kolejki, w bajtach

  /* ---------- narzedzia ---------- */
  const fmtSize = (n) => {
    if (n < 1024) return n + " B";
    const u = ["KB", "MB", "GB"]; let i = -1;
    do { n /= 1024; i++; } while (n >= 1024 && i < 2);
    return (n >= 100 ? n.toFixed(0) : n.toFixed(1)) + " " + u[i];
  };
  const fmtSpan = (s) => {
    s = Math.max(0, Math.round(s));
    if (s < 90) return "chwilę";
    if (s < 5400) return Math.round(s / 60) + " min";
    if (s < 172800) return Math.round(s / 3600) + " h";
    return Math.round(s / 86400) + " d";
  };
  const enc = (name) => encodeURIComponent(name).replace(/[()']/g, escape);
  const urlOf = (name) => API + enc(name);
  const stamp = () => new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-");
  const isImg = (n) => /\.(jpe?g|png|gif|webp|bmp|avif)$/i.test(n);
  const isTxt = (n) => /\.txt$/i.test(n);
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const extOf = (n) => { const m = /\.([A-Za-z0-9]{1,4})$/.exec(n); return m ? m[1].toUpperCase() : "PLIK"; };

  let toastT;
  function toast(msg, ms = 2600) {
    const t = $("toast");
    t.textContent = msg; t.hidden = false;
    clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, ms);
  }

  const safeName = (raw) => {
    let n = String(raw || "plik").replace(/[<>:"|?*\\/\u0000-\u001f]/g, "_").trim();
    n = n.replace(/^\.+/, "_");
    if (n.length > 140) { const m = /(\.[A-Za-z0-9]{1,6})$/.exec(n); n = n.slice(0, 130) + (m ? m[1] : ""); }
    return n || "plik";
  };
  const uniqueName = (name, taken) => {
    if (!taken.has(name)) return name;
    const m = /^(.*?)(\.[^.]*)?$/.exec(name);
    for (let i = 2; i < 1000; i++) {
      const c = (m[1] || "plik") + " (" + i + ")" + (m[2] || "");
      if (!taken.has(c)) return c;
    }
    return Date.now() + "-" + name;
  };
  const fileId = (f) => {  // krotki odcisk: ta sama nazwa+rozmiar+data => ten sam plik czesciowy
    const s = f.name + "|" + f.size + "|" + f.lastModified;
    let h1 = 0x811c9dc5, h2 = 0x1b873593;
    for (let i = 0; i < s.length; i++) {
      h1 = Math.imul(h1 ^ s.charCodeAt(i), 16777619) >>> 0;
      h2 = Math.imul(h2 + s.charCodeAt(i), 2654435761) >>> 0;
    }
    return "pd-" + h1.toString(36) + h2.toString(36) + "-" + f.size.toString(36);
  };

  /* ---------- polaczenie i logowanie ---------- */
  function setChip(state, text) {
    const c = $("chip");
    c.className = "chip " + state;
    c.lastElementChild.textContent = text;
  }

  async function fetchList() {
    const r = await fetch(API + "?ls", { credentials: "same-origin", cache: "no-store" });
    if (!r.ok) { const e = new Error("http " + r.status); e.status = r.status; throw e; }
    return r.json();
  }

  async function refresh() {
    let d;
    try { d = await fetchList(); }
    catch (e) {
      if (e.status === 401 || e.status === 403 || e.status === 404) return showLogin();
      setChip("bad", "brak połączenia");
      return;
    }
    if (!d.perms || !d.perms.includes("write")) {
      // Zalogowany, ale serwer nie pozwala zapisywac: to nie jest problem z haslem.
      if (d.acct && d.acct !== "*") return showLogin("Zalogowano jako " + d.acct + ", ale serwer nie pozwala zapisywać w katalogu wymiany (sprawdź uprawnienia /w/drop).");
      return showLogin();
    }
    loggedIn = true;
    $("login").hidden = true; $("app").hidden = false;
    setChip("ok", "połączono");
    if (d.cfg && d.cfg.lifetime) lifetime = d.cfg.lifetime;
    $("ttl").textContent = Math.round(lifetime / 3600) + " h";
    files = (d.files || [])
      .map((f) => ({ name: decodeURIComponent(f.href), size: f.sz, ts: f.ts }))
      .filter((f) => !f.name.endsWith(PART))
      .sort((a, b) => b.ts - a.ts);
    renderMeter(d.srvinf);
    renderList();
  }

  function showLogin(msg) {
    loggedIn = false;
    $("app").hidden = true; $("login").hidden = false;
    if (msg) $("loginErr").textContent = msg;
  }

  $("pwShow").addEventListener("change", (e) => { $("pw").type = e.target.checked ? "text" : "password"; });
  $("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("loginErr"); err.textContent = "";
    const pw = $("pw").value;
    const fd = new FormData(); fd.append("act", "login"); fd.append("cppwd", pw);
    try {
      await fetch("/?login", { method: "POST", body: fd, credentials: "same-origin" });
      await refresh();
      if (!loggedIn && !err.textContent) {
        // Rozroznij zle haslo od logowania, ktorego przegladarka nie zapamietala (ciasteczka).
        let good = false;
        try {
          const r = await fetch(API + "?ls", { headers: { PW: pw }, credentials: "omit", cache: "no-store" });
          const d = r.ok ? await r.json() : null;
          good = !!(d && d.perms && d.perms.includes("write"));
        } catch (_) {}
        err.textContent = good
          ? "Hasło jest poprawne, ale przeglądarka nie zapisała logowania (ciasteczka zablokowane lub tryb prywatny?)."
          : "Nieprawidłowe hasło.";
      }
      if (loggedIn) $("pw").value = "";
    } catch (_) { err.textContent = "Brak połączenia z serwerem."; }
  });

  /* ---------- lista odebranych ---------- */
  let capacity = 0;     // limit wolumenu w bajtach (z serwera); 0 = nieznany
  function renderMeter(info) {
    const m = $("meter");
    const rx = /of\s*([\d.]+)\s*(KiB|MiB|GiB)/.exec(String(info || ""));
    if (!rx) { capacity = 0; m.hidden = true; return; }
    capacity = rx[1] * { KiB: 1024, MiB: 1048576, GiB: 1073741824 }[rx[2]];
    // Licznik copyparty zanizalby rozmiar przy doklejaniu porcji - liczymy z listy plikow.
    const used = files.reduce((n, f) => n + f.size, 0);
    const pct = Math.min(100, (used / capacity) * 100);
    m.hidden = false; m.classList.toggle("full", pct > 90);
    $("meterBar").style.width = pct.toFixed(1) + "%";
    $("meterTxt").textContent = fmtSize(used) + " / " + fmtSize(capacity);
  }

  function thumbFor(f) {
    const t = document.createElement("div"); t.className = "thumb";
    if (isImg(f.name)) {
      const i = document.createElement("img");
      i.loading = "lazy"; i.alt = ""; i.src = urlOf(f.name) + "?th=w";
      i.onerror = () => { i.remove(); t.textContent = extOf(f.name); };
      t.appendChild(i);
    } else t.textContent = extOf(f.name);
    return t;
  }

  function metaFor(f) {
    const now = Date.now() / 1000;
    const ago = now - f.ts, left = f.ts + lifetime - now;
    return fmtSize(f.size) + " · " + (ago < 90 ? "przed chwilą" : fmtSpan(ago) + " temu") +
      " · znika za ~" + fmtSpan(left);
  }

  function renderList() {
    const ul = $("files");
    const fresh = [];
    if (known) for (const f of files) if (!known.has(f.name)) fresh.push(f.name);
    ul.textContent = "";
    for (const f of files) {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button"; b.className = "file" + (fresh.includes(f.name) ? " new" : "");
      b.appendChild(thumbFor(f));
      const t = document.createElement("div"); t.className = "t";
      const n = document.createElement("b"); n.textContent = f.name;
      const s = document.createElement("small"); s.textContent = metaFor(f);
      t.append(n, s); b.appendChild(t);
      b.addEventListener("click", () => openSheet(f));
      li.appendChild(b); ul.appendChild(li);
    }
    $("count").textContent = files.length ? "(" + files.length + ")" : "";
    $("empty").hidden = files.length > 0;
    $("bZip").hidden = files.length < 2;
    if (fresh.length) {
      toast(fresh.length === 1 ? "Nowy plik: " + fresh[0] : "Nowe pliki: " + fresh.length);
      if (navigator.vibrate) navigator.vibrate(40);
    }
    known = new Set(files.map((f) => f.name));
  }

  $("bZip").addEventListener("click", () => { location.href = API + "?zip"; });

  /* ---------- arkusz akcji dla pliku ---------- */
  let cur = null;
  function openSheet(f) {
    cur = f;
    const th = thumbFor(f); th.id = "sThumb";
    $("sThumb").replaceWith(th);
    $("sName").textContent = f.name;
    $("sMeta").textContent = metaFor(f);
    const a = $("sDown");
    a.href = urlOf(f.name) + "?dl"; a.download = f.name;
    $("sCopy").textContent = isTxt(f.name) ? "Kopiuj tekst" : "Kopiuj link";
    $("sShare").hidden = !navigator.share;
    $("sheetBg").hidden = false; $("sheet").hidden = false;
  }
  function closeSheets() {
    $("sheetBg").hidden = true; $("sheet").hidden = true; $("noteSheet").hidden = true;
  }
  $("sheetBg").addEventListener("click", closeSheets);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheets(); });

  $("sCopy").addEventListener("click", async () => {
    if (!cur) return;
    try {
      let text = location.origin + urlOf(cur.name);
      if (isTxt(cur.name) && cur.size < 200000) text = await (await fetch(urlOf(cur.name), { credentials: "same-origin" })).text();
      await navigator.clipboard.writeText(text);
      toast("Skopiowano");
    } catch (_) { toast("Nie udało się skopiować"); }
    closeSheets();
  });

  $("sShare").addEventListener("click", async () => {
    if (!cur) return;
    const f = cur;
    try {
      const r = await fetch(urlOf(f.name), { credentials: "same-origin" });
      const blob = await r.blob();
      const file = new File([blob], f.name, { type: blob.type });
      if (navigator.canShare && navigator.canShare({ files: [file] })) await navigator.share({ files: [file] });
      else await navigator.share({ title: f.name, url: location.origin + urlOf(f.name) });
    } catch (e) { if (e && e.name !== "AbortError") toast("Nie udało się udostępnić"); }
    closeSheets();
  });

  $("sDel").addEventListener("click", async () => {
    if (!cur || !confirm("Usunąć „" + cur.name + "”?")) return;
    const name = cur.name; closeSheets();
    try {
      const r = await fetch(urlOf(name) + "?delete", { method: "POST", credentials: "same-origin" });
      if (!r.ok) throw new Error();
      toast("Usunięto"); known && known.delete(name); refresh();
    } catch (_) { toast("Nie udało się usunąć"); }
  });

  /* ---------- wysylanie ---------- */
  const orb = $("orb");
  function setProgress() {
    const p = total ? Math.min(1, sent / total) : 0;
    $("progArc").style.strokeDashoffset = String(352 * (1 - p));
    $("orbSub").textContent = Math.round(p * 100) + "% · " + fmtSize(sent) + " z " + fmtSize(total);
  }
  function busyUi(on) {
    orb.classList.toggle("busy", on);
    $("orbTitle").textContent = on ? "Wysyłam…" : "Wyślij";
    if (!on) { $("orbSub").textContent = "dotknij lub upuść pliki"; $("progArc").style.strokeDashoffset = "352"; }
  }

  function queueRow(file) {
    const q = document.createElement("div"); q.className = "q";
    const n = document.createElement("span"); n.className = "n"; n.textContent = file.name;
    const s = document.createElement("span"); s.className = "s"; s.textContent = "w kolejce";
    const bar = document.createElement("div"); bar.className = "bar";
    const i = document.createElement("i"); bar.appendChild(i);
    q.append(n, s, bar); $("queue").appendChild(q);
    return { q, s, i };
  }

  function putChunk(url, blob, onBytes) {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open("PUT", url); x.withCredentials = true;
      x.upload.onprogress = (e) => onBytes(e.loaded);
      x.onload = () => (x.status >= 200 && x.status < 300 ? resolve() : reject(Object.assign(new Error(x.responseText.slice(0, 160)), { status: x.status })));
      x.onerror = () => reject(Object.assign(new Error("sieć"), { status: 0 }));
      x.ontimeout = x.onerror; x.timeout = 120000;
      x.send(blob);
    });
  }

  async function partSize(url) {
    const r = await fetch(url, { method: "HEAD", credentials: "same-origin", cache: "no-store" });
    if (r.status === 404) return 0;
    if (!r.ok) throw Object.assign(new Error("http " + r.status), { status: r.status });
    return parseInt(r.headers.get("content-length") || "0", 10);
  }

  const post = (url) => fetch(url, { method: "POST", credentials: "same-origin" });

  let fileBase = 0;   // bajty kolejki wyslane przed biezacym plikiem

  function paint(ui, file, done) {
    const p = file.size ? done / file.size : 1;
    ui.i.style.width = (p * 100).toFixed(1) + "%";
    ui.s.textContent = Math.round(p * 100) + "%";
  }

  async function uploadOne(file, ui) {
    const part = API + fileId(file) + PART;
    let off = 0;
    try { off = await partSize(part); } catch (_) { off = 0; }
    if (off > file.size) { await post(part + "?delete"); off = 0; }
    sent = fileBase + off; paint(ui, file, off); setProgress();

    if (file.size === 0) await putChunk(part + "?apnd&ck", new Blob([]), () => {});
    let fails = 0;
    while (off < file.size) {
      const end = Math.min(file.size, off + CHUNK);
      try {
        await putChunk(part + "?apnd&ck", file.slice(off, end), (loaded) => {
          sent = fileBase + off + loaded; paint(ui, file, off + loaded); setProgress();
        });
        off = end; fails = 0;
      } catch (e) {
        if (e.status >= 400 && e.status < 500 && e.status !== 408 && e.status !== 429) {
          await post(part + "?delete").catch(() => {});
          throw new Error(e.status === 403 || e.status === 413 ? "serwer odrzucił (limit miejsca?)" : (e.message || "odrzucone"));
        }
        if (++fails > 8) throw new Error("brak sieci");
        ui.s.textContent = navigator.onLine ? "ponawiam…" : "czekam na sieć…";
        if (!navigator.onLine) await new Promise((r) => addEventListener("online", r, { once: true }));
        await wait(Math.min(8000, 800 * fails));
        try { off = Math.min(file.size, await partSize(part)); } catch (_) {}   // serwer wie najlepiej, ile ma
      }
      sent = fileBase + off; paint(ui, file, off); setProgress();
    }

    const taken = new Set(files.map((f) => f.name));
    try { (await fetchList()).files.forEach((f) => taken.add(decodeURIComponent(f.href))); } catch (_) {}
    const finalName = uniqueName(safeName(file.name), taken);
    const r = await post(part + "?move=" + encodeURIComponent(API + finalName));
    const reply = (await r.text().catch(() => "")).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
    if (!r.ok || !/^k($|\s)/.test(reply)) {
      await post(part + "?delete").catch(() => {});
      throw new Error(/dup/i.test(reply) ? "ten plik już tu jest" : "serwer odrzucił: " + reply.slice(0, 80));
    }
    if (known) known.add(finalName);
    return finalName;
  }

  async function pump() {
    if (working) return;
    working = true; busyUi(true);
    let wl = null;
    try { if (navigator.wakeLock) wl = await navigator.wakeLock.request("screen"); } catch (_) {}
    let ok = 0, bad = 0;
    while (pending.length) {
      const { file, ui } = pending.shift();
      fileBase = sent;
      ui.s.textContent = "wysyłam…";
      try {
        await uploadOne(file, ui);
        sent = fileBase + file.size; paint(ui, file, file.size); setProgress();
        ui.q.classList.add("done"); ui.s.textContent = "gotowe"; ok++;
      } catch (e) {
        ui.q.classList.add("err"); ui.s.textContent = e.message || "błąd"; bad++;
        total -= file.size; sent = fileBase; if (sent > total) sent = total;
      }
      setTimeout(() => ui.q.remove(), bad ? 6000 : 2200);
    }
    if (wl) wl.release().catch(() => {});
    working = false; total = 0; sent = 0; busyUi(false);
    toast(bad ? "Wysłano " + ok + ", błędy: " + bad : ok === 1 ? "Wysłano" : "Wysłano " + ok + (ok < 5 ? " pliki" : " plików"));
    refresh();
  }

  function enqueue(list) {
    const arr = Array.from(list || []).filter((f) => f && typeof f.size === "number");
    if (!arr.length) return;
    if (!loggedIn) return toast("Najpierw się zaloguj");
    if (capacity) {
      const used = files.reduce((n, f) => n + f.size, 0);
      const incoming = arr.reduce((n, f) => n + f.size, 0) + pending.reduce((n, p) => n + p.file.size, 0);
      if (used + incoming > capacity) {
        return toast("Za mało miejsca: wolne " + fmtSize(Math.max(0, capacity - used)) + ", do wysłania " + fmtSize(incoming), 5000);
      }
    }
    for (const file of arr) {
      total += file.size;
      pending.push({ file, ui: queueRow(file) });
    }
    pump();
  }

  /* ---------- zrodla plikow ---------- */
  const pick = (input) => { input.value = ""; input.click(); };
  orb.addEventListener("click", () => pick($("fAny")));
  $("bPhotos").addEventListener("click", () => pick($("fPhotos")));
  $("bCamera").addEventListener("click", () => pick($("fCamera")));
  for (const id of ["fAny", "fPhotos", "fCamera"]) $(id).addEventListener("change", (e) => enqueue(e.target.files));

  $("bNote").addEventListener("click", () => {
    $("sheetBg").hidden = false; $("noteSheet").hidden = false; $("noteText").value = "";
    setTimeout(() => $("noteText").focus(), 50);
  });
  $("noteCancel").addEventListener("click", closeSheets);
  $("noteSend").addEventListener("click", () => {
    const text = $("noteText").value.trim();
    if (!text) return;
    closeSheets();
    enqueue([new File([text], "notatka-" + stamp() + ".txt", { type: "text/plain" })]);
  });

  let dragDepth = 0;
  const hasFiles = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
  addEventListener("dragenter", (e) => { if (hasFiles(e)) { dragDepth++; $("veil").hidden = false; orb.classList.add("over"); } });
  addEventListener("dragleave", (e) => { if (hasFiles(e) && --dragDepth <= 0) { dragDepth = 0; $("veil").hidden = true; orb.classList.remove("over"); } });
  addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
  addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault(); dragDepth = 0; $("veil").hidden = true; orb.classList.remove("over");
    enqueue(e.dataTransfer.files);
  });
  addEventListener("paste", (e) => {
    const fl = e.clipboardData && e.clipboardData.files;
    if (fl && fl.length) enqueue(fl);
  });

  /* ---------- odbior z menu "Udostepnij" (PWA share_target) ---------- */
  async function takeShared() {
    const q = new URLSearchParams(location.search);
    const n = parseInt(q.get("shared") || "0", 10);
    if (!n || !("caches" in window)) return;
    history.replaceState(null, "", "/");
    const cache = await caches.open("pd-share");
    const got = [];
    for (let i = 0; i < n; i++) {
      const r = await cache.match("/_shared/" + i);
      if (!r) continue;
      const name = decodeURIComponent(r.headers.get("X-Name") || "plik");
      got.push(new File([await r.blob()], name, {
        type: r.headers.get("Content-Type") || "",
        lastModified: parseInt(r.headers.get("X-Modified") || String(Date.now()), 10) }));
      await cache.delete("/_shared/" + i);
    }
    enqueue(got);
  }

  /* ---------- start ---------- */
  let poll;
  function schedule() {
    clearInterval(poll);
    poll = setInterval(() => { if (!document.hidden && loggedIn) refresh(); }, 5000);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  addEventListener("online", refresh);
  addEventListener("offline", () => setChip("bad", "offline"));

  if ("serviceWorker" in navigator && isSecureContext) {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
  }
  refresh().then(takeShared);
  schedule();
})();
