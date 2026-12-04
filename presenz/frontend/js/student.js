/* Student screens: Dashboard (MainMenu), Mark Attendance, Enrol face, View History */
P.student.routes = {
  "": dashboard, mark: markView, enroll: enrollView, history: historyView,
};

async function dashboard(el) {
  const d = await P.api("/api/student/overview");
  const first = P.user.name.split(" ")[0];
  const sessions = d.active_sessions;
  el.innerHTML = `
    <div class="hero">
      <div class="ring" style="--p:${d.overall}"><span>${d.overall}%</span></div>
      <div class="grow"><h1>Hi ${P.esc(first)}</h1><p>${d.counts.PRESENT + d.counts.LATE} of ${d.counts.PRESENT + d.counts.LATE + d.counts.ABSENT} classes attended.</p></div>
    </div>
    <div class="spacer"></div>
    ${d.face_enrolled ? "" : `<div class="card" style="border-color:var(--blue-500)"><div class="row"><div class="grow"><h2>Register your face first</h2><p class="muted" style="margin:4px 0 0">One-time step: it lets PRESENZ confirm it's really you. Only an encrypted template is stored.</p></div><a class="btn" href="#/enroll">${P.icons.face} Register face</a></div></div><div class="spacer"></div>`}
    <h2>Attendance open now</h2><div class="spacer"></div>
    ${sessions.length ? `<div class="auto-grid">${sessions.map((s) => `
      <div class="card session-card"><div class="row" style="justify-content:space-between"><b>${P.esc(s.course.code)}</b><span class="chip live">Live</span></div>
        <h3>${P.esc(s.course.name)}</h3><p class="muted small" style="margin:4px 0 14px">${P.esc(s.geofence.name)} - closes ${P.fmtTime(s.end_time)}</p>
        ${s.marked ? `<div class="result ok" style="padding:14px"><b>Marked ${P.chip(s.marked)}</b></div>` : `<a class="btn big" href="#/${d.face_enrolled ? "mark/" + s.session_id : "enroll"}">${P.icons.check} Mark attendance</a>`}
      </div>`).join("")}</div>` : `<div class="card">${P.empty("No class is taking attendance right now", "You'll get a notification when your teacher opens a session.")}</div>`}
    <div class="spacer"></div><h2>My classes</h2><div class="spacer"></div>
    <div class="auto-grid">${d.courses.map((c) => `<div class="card"><div class="row" style="justify-content:space-between"><b>${P.esc(c.code)}</b><span class="small muted">${c.days.join(", ")} ${c.start}</span></div>
      <h3>${P.esc(c.name)}</h3><p class="muted small" style="margin:2px 0 10px">${P.esc(c.teacher)} - ${P.esc(c.classroom)}</p>
      <div class="row" style="justify-content:space-between"><span class="small muted">Attendance</span><b>${c.percentage}%</b></div>${P.bar(c.percentage)}</div>`).join("") || P.empty("You are not enrolled in any class yet")}</div>`;
  // refresh live sessions while the page is open
  return P.every(el, 30000, () => { if (!document.hidden) route(); });
}

/* ---- camera helper shared by enrol/mark */
async function setupCamera(el, statusCb) {
  const video = P.$("#cam", el), msg = P.$("#camMsg", el);
  let stream = null;
  try {
    msg.textContent = "Loading face recognition...";
    await P.face.load();
    msg.textContent = "Starting camera...";
    stream = await P.face.startCamera(video);
    msg.hidden = true; statusCb?.("camera", "ok");
  } catch (e) {
    msg.hidden = false; msg.textContent = e.message; statusCb?.("camera", "bad", e.message);
  }
  return { video, stream, stop: () => P.face.stop(stream), ok: !!stream };
}

const cameraBox = `<div class="camera"><video id="cam" playsinline muted aria-label="Camera preview"></video><div class="overlay"><div class="oval"></div></div><div class="msg" id="camMsg">Starting camera...</div></div>`;

function stepper(el, ids) {
  return (id, state, text) => { const li = P.$(`[data-step="${id}"]`, el); if (!li) return; li.className = state; if (text) P.$(".t", li).textContent = text; P.$(".dot", li).textContent = state === "ok" ? "✓" : state === "bad" ? "!" : P.$(".dot", li).dataset.n; };
}

async function enrollView(el) {
  el.innerHTML = `<div class="page-head"><div><h1>Register your face</h1><p class="muted">Look straight at the camera in good light. We take 3 samples.</p></div></div>
    <div class="verify"><div>${cameraBox}</div><div class="card"><ol class="steps"><li data-step="camera"><span class="dot" data-n="1">1</span><span class="t">Camera ready</span></li>
      <li data-step="samples"><span class="dot" data-n="2">2</span><span class="t">Capture 3 face samples</span></li></ol><div class="spacer"></div>
      <div id="enrErr"></div><button class="btn big" id="enrBtn" disabled>${P.icons.face} Capture &amp; register</button>
      <p class="small muted">Privacy: your photo is never uploaded or stored. The browser converts your face into a numeric template which is encrypted on the server.</p></div></div>`;
  const step = stepper(el);
  const cam = await setupCamera(el, step);
  P.$("#enrBtn").disabled = !cam.ok;
  P.$("#enrBtn").onclick = async (e) => {
    P.$("#enrErr").innerHTML = "";
    try {
      await P.busy(e.target, async () => {
        const samples = [];
        for (let i = 0; i < 3; i++) { step("samples", "busy", `Capturing sample ${i + 1} of 3...`); samples.push(await P.face.describe(cam.video)); await new Promise((r) => setTimeout(r, 500)); }
        const avg = samples[0].map((_, j) => samples.reduce((s, v) => s + v[j], 0) / samples.length);
        await P.api("/api/student/face/enroll", { method: "POST", body: { descriptor: avg } });
      });
      step("samples", "ok", "Face registered"); P.user.face_enrolled = true;
      P.toast("Face registered. You can now mark attendance.", "success");
      setTimeout(() => (location.hash = "#/"), 900);
    } catch (ex) { step("samples", "bad", ex.message); P.$("#enrErr").innerHTML = `<div class="form-error" role="alert">${P.esc(ex.message)}</div>`; }
  };
  return () => cam.stop();
}

async function markView(el, [sid]) {
  const d = await P.api("/api/student/overview");
  const s = d.active_sessions.find((x) => x.session_id === sid);
  if (!d.face_enrolled) { location.hash = "#/enroll"; return; }
  if (!s) { el.innerHTML = `<div class="card">${P.empty("Attendance window is closed", "This session has ended.")}<div class="center"><a class="btn" href="#/">Back home</a></div></div>`; return; }
  if (s.marked) { el.innerHTML = `<div class="card"><div class="result ok"><div class="big">✓</div><h2>Already marked</h2><p>Attendance already marked for this session (${s.marked.toLowerCase()}).</p></div><div class="spacer"></div><a class="btn" href="#/">Back home</a></div>`; return; }
  el.innerHTML = `
    <div class="page-head"><div><h1>Mark attendance</h1><p class="muted">${P.esc(s.course.code)} - ${P.esc(s.course.name)} - closes ${P.fmtTime(s.end_time)}</p></div></div>
    <div class="verify"><div>${cameraBox}<div class="spacer"></div><div id="map" aria-label="Map showing your location and the classroom boundary"></div></div>
      <div><div class="card"><ol class="steps"><li data-step="camera"><span class="dot" data-n="1">1</span><span class="t">Camera ready</span></li>
        <li data-step="gps"><span class="dot" data-n="2">2</span><span class="t">Finding your location...</span></li>
        <li data-step="face"><span class="dot" data-n="3">3</span><span class="t">Face verification</span></li>
        <li data-step="loc"><span class="dot" data-n="4">4</span><span class="t">Inside classroom boundary</span></li></ol><div class="spacer"></div>
        <div id="result"></div><button class="btn big" id="markBtn" disabled>${P.icons.check} Verify &amp; mark attendance</button></div></div></div>`;
  const step = stepper(el);
  let pos = null, watchId = null;
  const map = P.mapPicker(P.$("#map"), { lat: s.geofence.lat, lng: s.geofence.lng, radius: s.geofence.radius, editable: false });
  let you = null;
  const onPos = (p) => {
    pos = { lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy };
    step("gps", "ok", `Location found (±${Math.round(pos.accuracy)} m)`);
    if (map.map) { if (!you) you = L.circleMarker([pos.lat, pos.lng], { radius: 8, color: "#fff", weight: 3, fillColor: "#e11d48", fillOpacity: 1 }).addTo(map.map); else you.setLatLng([pos.lat, pos.lng]);
      map.map.fitBounds(L.latLngBounds([[pos.lat, pos.lng], [s.geofence.lat, s.geofence.lng]]).pad(.5), { maxZoom: 18 }); }
    refresh();
  };
  const onPosErr = (e) => step("gps", "bad", e.code === 1 ? "Location access required" : e.code === 3 ? "Unable to determine location accurately" : "Please enable location services");
  if (navigator.geolocation) watchId = navigator.geolocation.watchPosition(onPos, onPosErr, { enableHighAccuracy: true, maximumAge: 3000, timeout: 20000 });
  else onPosErr({ code: 2 });
  const cam = await setupCamera(el, step);
  const refresh = () => { P.$("#markBtn").disabled = !(cam.ok && pos); };
  refresh();
  P.$("#markBtn").onclick = async (e) => {
    const out = P.$("#result"); out.innerHTML = "";
    ["face", "loc"].forEach((k) => step(k, "", null));
    try {
      await P.busy(e.target, async () => {
        step("face", "busy", "Scanning your face...");
        const descriptor = await P.face.describe(cam.video);
        const r = await P.api("/api/student/attendance/mark", { method: "POST", body: { session_id: sid, descriptor, ...pos } }).catch((ex) => { throw ex; });
        step("face", "ok", "Face verified"); step("loc", "ok", `Inside boundary (${r.distance_m} m from centre)`);
        out.innerHTML = `<div class="result ok" role="alert"><div class="big">✓</div><h2>Attendance marked</h2><p>${P.esc(r.course)} recorded as <b>${r.status.toLowerCase()}</b> at ${P.fmtTime(r.timestamp)}.</p></div><div class="spacer"></div><a class="btn" href="#/">Done</a>`;
        e.target.hidden = true; cam.stop();
      });
    } catch (ex) {
      const faceFail = ex.code === "FACE_MISMATCH" || ex.code === "INVALID_FACE" || !ex.code || ex.code === "ERROR" && !ex.status;
      if (["OUTSIDE_GEOFENCE", "WEAK_GPS", "LOCATION_REQUIRED"].includes(ex.code)) { step("face", "ok", "Face verified"); step("loc", "bad", ex.message); } else step("face", "bad", ex.message);
      out.innerHTML = `<div class="result bad" role="alert"><h2>Not marked</h2><p>${P.esc(ex.message)}</p></div><div class="spacer"></div>`;
      if (["WINDOW_CLOSED", "ALREADY_MARKED"].includes(ex.code)) e.target.hidden = true;
    }
  };
  return () => { cam.stop(); if (watchId != null) navigator.geolocation.clearWatch(watchId); map.remove?.(); };
}

async function historyView(el) {
  const ov = await P.api("/api/student/overview");
  el.innerHTML = `<div class="page-head"><div><h1>My attendance</h1><p class="muted">Your complete attendance history.</p></div>
    <div style="min-width:220px"><label class="sr-only" for="hc">Class</label><select id="hc"><option value="">All classes</option>${ov.courses.map((c) => `<option value="${c.id}">${P.esc(c.code)} - ${P.esc(c.name)}</option>`).join("")}</select></div></div>
    <div id="hbody"></div>`;
  const load = async () => {
    const id = P.$("#hc").value;
    const h = await P.api("/api/student/history" + (id ? `?course_id=${id}` : ""));
    if (!h.rows.length) { P.$("#hbody").innerHTML = `<div class="card">${P.empty("No records", "Your attendance will show up here after your first class.")}</div>`; return; }
    P.$("#hbody").innerHTML = `
      <div class="grid cols-4"><div class="card stat"><b>${h.percentage}%</b><span>Overall</span></div><div class="card stat green"><b>${h.counts.PRESENT}</b><span>Present</span></div>
        <div class="card stat amber"><b>${h.counts.LATE}</b><span>Late</span></div><div class="card stat red"><b>${h.counts.ABSENT}</b><span>Absent</span></div></div>
      <div class="card"><h3>Trend</h3><div class="chart-box"><canvas id="hch"></canvas></div></div>
      <div class="card"><div class="table-wrap"><table><thead><tr><th>Date</th><th>Class</th><th>Status</th><th>Method</th></tr></thead><tbody>
        ${h.rows.map((r) => `<tr><td>${P.fmtDateTime(r.timestamp)}</td><td><b>${P.esc(r.course)}</b> <span class="muted">${P.esc(r.course_name)}</span></td><td>${P.chip(r.status)}</td><td class="muted">${({ "FACE+GPS": "Face + GPS", MANUAL: "Teacher", AUTO: "System" })[r.method] || "-"}</td></tr>`).join("")}</tbody></table></div></div>`;
    P.destroyCharts();
    P.chart(P.$("#hch"), { type: "line", data: { labels: h.trend.map((t) => P.fmtDate(t.date + "T00:00")), datasets: [{ data: h.trend.map((t) => t.percentage), borderColor: "#2554e0", backgroundColor: "rgba(37,84,224,.12)", fill: true, tension: .3, pointRadius: 4 }] }, options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { min: 0, max: 100 } } } });
  };
  P.$("#hc").onchange = load; await load();
}
