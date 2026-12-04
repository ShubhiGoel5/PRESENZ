/* Shared UI helpers: global namespace P */
const P = { user: null, token: null, student: {}, teacher: {}, admin: {} };

P.esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
P.$ = (sel, el = document) => el.querySelector(sel);
P.$$ = (sel, el = document) => [...el.querySelectorAll(sel)];

/* ---------- storage (wrapped: may be blocked) */
P.store = {
  get(k) { try { return localStorage.getItem(k) || sessionStorage.getItem(k); } catch { return null; } },
  set(k, v, persist) { try { (persist ? localStorage : sessionStorage).setItem(k, v); } catch {} },
  del(k) { try { localStorage.removeItem(k); sessionStorage.removeItem(k); } catch {} },
};

/* ---------- api */
P.api = async function (path, { method = "GET", body, raw = false, form } = {}) {
  const headers = {};
  if (P.token) headers.Authorization = "Bearer " + P.token;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  try { res = await fetch(path, { method, headers, body: payload }); }
  catch { throw Object.assign(new Error("Cannot reach the server. Check your internet connection."), { code: "NETWORK" }); }
  if (!res.ok) {
    let d = {};
    try { d = (await res.json()).detail || {}; } catch {}
    const err = Object.assign(new Error(d.message || "Something went wrong"), { code: d.code || "ERROR", status: res.status });
    if (res.status === 401 && P.token && path !== "/api/auth/login") P.onSessionExpired?.(err.message);
    throw err;
  }
  return raw ? res : res.json();
};

/* ---------- timers bound to a view: they stop by themselves once the view is gone or the user logged out */
P.every = (el, ms, fn) => {
  const id = setInterval(() => { if (!el.isConnected || !P.user) return clearInterval(id); fn(); }, ms);
  return () => clearInterval(id);
};

/* ---------- toast + modal */
P.toast = (msg, kind = "") => {
  const t = document.createElement("div");
  t.className = "toast " + kind; t.textContent = msg;
  P.$("#toasts").append(t);
  setTimeout(() => t.remove(), 4200);
};
P.modal = (html, { wide = false } = {}) => {
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true">${html}</div>`;
  const prev = document.activeElement;
  const close = () => { bg.remove(); document.removeEventListener("keydown", onKey); prev?.focus?.(); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  bg.addEventListener("mousedown", (e) => { if (e.target === bg) close(); });
  document.body.append(bg);
  P.$("input, select, button", bg)?.focus();
  return { el: bg.firstElementChild, close };
};
P.confirm = (title, text, okLabel = "Confirm", danger = true) => new Promise((resolve) => {
  const m = P.modal(`<h2>${P.esc(title)}</h2><p class="muted">${P.esc(text)}</p>
    <div class="actions"><button class="btn secondary" data-no>Cancel</button><button class="btn ${danger ? "danger" : ""}" data-yes>${P.esc(okLabel)}</button></div>`);
  P.$("[data-no]", m.el).onclick = () => { m.close(); resolve(false); };
  P.$("[data-yes]", m.el).onclick = () => { m.close(); resolve(true); };
});
P.busy = async (btn, fn) => {
  const label = btn.innerHTML; btn.disabled = true; btn.innerHTML = "Please wait...";
  try { return await fn(); } finally { btn.disabled = false; btn.innerHTML = label; }
};

/* ---------- formatting */
P.fmtTime = (iso) => iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "-";
P.fmtDate = (iso) => iso ? new Date(iso).toLocaleDateString([], { day: "2-digit", month: "short", year: "numeric" }) : "-";
P.fmtDateTime = (iso) => iso ? `${P.fmtDate(iso)}, ${P.fmtTime(iso)}` : "-";
P.today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
P.initials = (n) => (n || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
P.chip = (status) => `<span class="chip ${status}">${({ PRESENT: "Present", LATE: "Late", ABSENT: "Absent", PENDING: "Pending" })[status] || status}</span>`;
P.bar = (pct) => `<div class="progress ${pct < 75 ? "low" : "ok"}" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pct}%"></i></div>`;
P.empty = (text, sub = "") => `<div class="empty"><svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="12" r="9"/><path d="M8 12h8"/></svg><div><b>${P.esc(text)}</b></div><div class="small">${P.esc(sub)}</div></div>`;

/* ---------- icons */
const ic = (d) => `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
P.icons = {
  home: ic('<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>'),
  check: ic('<path d="M5 13l4 4 10-11"/>'),
  history: ic('<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 8v5l3 2"/>'),
  user: ic('<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>'),
  users: ic('<circle cx="9" cy="8" r="3.5"/><path d="M2 20c0-3.5 3.5-5.5 7-5.5s7 2 7 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c2.4.6 4 2.2 4 5.2"/>'),
  table: ic('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 4v16"/>'),
  report: ic('<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h7"/>'),
  school: ic('<path d="M3 9l9-5 9 5-9 5z"/><path d="M7 11.5V16c0 1.5 2.2 3 5 3s5-1.5 5-3v-4.5"/>'),
  bell: ic('<path d="M6 16V11a6 6 0 1 1 12 0v5l2 2H4z"/><path d="M10 21h4"/>'),
  out: ic('<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>'),
  logo: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 13l4 4 10-11"/></svg>',
  pin: ic('<path d="M12 21s7-6.2 7-11a7 7 0 1 0-14 0c0 4.8 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>'),
  face: ic('<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M9 10v1M15 10v1M9.5 15c1.5 1.3 3.5 1.3 5 0"/>'),
};

/* ---------- charts (Chart.js, destroyed on route change) */
P.charts = [];
P.chart = (canvas, cfg) => {
  if (!window.Chart || !canvas) return null;
  const css = getComputedStyle(document.documentElement);
  Chart.defaults.color = css.getPropertyValue("--muted").trim() || "#5b6785";
  Chart.defaults.font.family = "system-ui, sans-serif";
  const c = new Chart(canvas, cfg); P.charts.push(c); return c;
};
P.destroyCharts = () => { P.charts.forEach((c) => c.destroy()); P.charts = []; };

/* ---------- maps */
P.mapPicker = (el, { lat, lng, radius, onPick, editable = true }) => {
  if (!window.L) { el.innerHTML = '<div class="empty">Map unavailable offline</div>'; return {}; }
  const map = L.map(el).setView([lat, lng], 17);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "&copy; OpenStreetMap" }).addTo(map);
  const marker = L.marker([lat, lng], { draggable: editable }).addTo(map);
  const circle = L.circle([lat, lng], { radius, color: "#2554e0", fillOpacity: .12 }).addTo(map);
  const set = (la, ln) => { marker.setLatLng([la, ln]); circle.setLatLng([la, ln]); onPick?.(la, ln); };
  if (editable) {
    map.on("click", (e) => set(e.latlng.lat, e.latlng.lng));
    marker.on("dragend", () => { const p = marker.getLatLng(); set(p.lat, p.lng); });
  }
  setTimeout(() => map.invalidateSize(), 80);
  return { map, marker, circle, set, remove: () => map.remove() };
};

/* ---------- geolocation (promise) with the doc's failure messages */
P.getPosition = () => new Promise((resolve, reject) => {
  if (!navigator.geolocation) return reject(new Error("Please enable location services"));
  navigator.geolocation.getCurrentPosition(
    (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }),
    (e) => reject(new Error(e.code === 1 ? "Location access required" : e.code === 3 ? "Unable to determine location accurately" : "Please enable location services")),
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 5000 });
});

/* ---------- face (face-api.js, in-browser embeddings) */
P.face = {
  ready: null,
  load() {
    if (!window.faceapi) return Promise.reject(new Error("Face recognition library failed to load. Check your internet connection."));
    if (!this.ready) {
      const url = "https://cdn.jsdelivr.net/npm/@vladmandic/face-api@1.7.12/model/";
      this.ready = Promise.all([faceapi.nets.tinyFaceDetector.loadFromUri(url), faceapi.nets.faceLandmark68Net.loadFromUri(url),
        faceapi.nets.faceRecognitionNet.loadFromUri(url)]).catch((e) => { this.ready = null; throw new Error("Could not load face models. Check your internet connection."); });
    }
    return this.ready;
  },
  async startCamera(video) {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("Camera is not available. Use HTTPS or localhost.");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: 640, height: 480 }, audio: false });
      video.srcObject = stream; await video.play(); return stream;
    } catch (e) {
      throw Object.assign(new Error(e.name === "NotAllowedError" ? "Camera permission denied. Allow camera access in your browser settings." : "Camera not available on this device."), { code: "CAMERA" });
    }
  },
  stop(stream) { stream?.getTracks().forEach((t) => t.stop()); },
  async describe(video, tries = 6) {
    for (let i = 0; i < tries; i++) {
      const r = await faceapi.detectSingleFace(video, new faceapi.TinyFaceDetectorOptions({ inputSize: 320, scoreThreshold: 0.5 })).withFaceLandmarks().withFaceDescriptor();
      if (r) return Array.from(r.descriptor);
      await new Promise((ok) => setTimeout(ok, 250));
    }
    throw new Error("Face not detected. Face the camera in good light and try again.");
  },
};
