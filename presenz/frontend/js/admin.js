/* Administrator screens: Dashboard, Manage Users, Manage Classes (+ classrooms/geofence) */
P.admin.routes = { "": aDashboard, users: aUsers, classes: aClasses };

async function aDashboard(el) {
  const d = await P.api("/api/admin/dashboard");
  const t = d.totals;
  el.innerHTML = `
    <div class="page-head"><div><h1>System dashboard</h1><p class="muted">Live overview of the whole institution.</p></div>
      <div class="row"><a class="btn secondary sm" href="#/users">Manage users</a><a class="btn secondary sm" href="#/classes">Manage classes</a><a class="btn sm" href="#/reports">Reports</a></div></div>
    <div class="grid cols-4"><div class="card stat"><b>${t.students.toLocaleString()}</b><span>Total students</span></div>
      <div class="card stat green"><b>${d.today.percentage}%</b><span>Today's attendance</span></div>
      <div class="card stat"><b>${t.teachers}</b><span>Teachers</span></div>
      <div class="card stat ${t.live_sessions ? "amber" : ""}"><b>${t.live_sessions}</b><span>Live sessions</span></div></div>
    ${d.pending_resets ? `<div class="card" style="border-color:var(--amber)"><div class="row"><div class="grow"><b>${d.pending_resets} password reset request${d.pending_resets > 1 ? "s" : ""}</b><div class="muted small">Open Manage users to issue a temporary password.</div></div><a class="btn sm" href="#/users">Review</a></div></div>` : ""}
    <div class="grid cols-2" style="margin-top:16px"><div class="card"><h3>Attendance, last 7 days</h3><div class="chart-box"><canvas id="tr"></canvas></div></div>
      <div class="card"><h3>Attendance by class</h3><div class="chart-box"><canvas id="pc"></canvas></div></div></div>
    <div class="card" style="margin-top:16px"><h3>Face match quality</h3><p class="muted small" style="margin:2px 0 10px">Distance between a live face and the registered one (lower = closer). Accepted if at most <b>${d.face.threshold}</b>.</p>
      ${d.face.matched.n + d.face.rejected.n ? `<div class="grid cols-4"><div class="stat green"><b>${d.face.matched.n}</b><span>Accepted</span></div><div class="stat"><b>${d.face.matched.p95 ?? "-"}</b><span>Accepted, 95th percentile</span></div>
        <div class="stat red"><b>${d.face.rejected.n}</b><span>Rejected</span></div><div class="stat"><b>${d.face.rejected.min ?? "-"}</b><span>Closest rejected</span></div></div>
        <p class="small muted" style="margin:10px 0 0">${d.face.matched.p95 != null && d.face.matched.p95 > d.face.threshold * 0.9 ? "Many genuine students are near the limit; consider raising FACE_MATCH_THRESHOLD slightly." : "Genuine matches sit comfortably under the limit."}</p>` : P.empty("No face checks yet", "Statistics appear after students mark attendance.")}</div>
    <div class="grid cols-2" style="margin-top:16px"><div class="card"><h3>Alerts</h3><div class="spacer"></div>
      ${d.alerts.length ? d.alerts.map((a) => `<div style="padding:8px 0;border-bottom:1px solid var(--line)"><span class="chip warn">${P.esc(a.title)}</span><div class="small" style="margin-top:4px">${P.esc(a.message)}</div><div class="small muted">${P.fmtDateTime(a.at)}</div></div>`).join("") : P.empty("No alerts", "Anomalies such as mass absence appear here.")}</div>
      <div class="card"><h3>Recent activity</h3><div class="spacer"></div>
      ${d.activity.length ? d.activity.map((a) => `<div class="row" style="justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--line)"><span>${P.esc(a.student)} <span class="muted small">${P.esc(a.course)}</span></span><span>${P.chip(a.status)} <span class="small muted">${P.fmtTime(a.at)}</span></span></div>`).join("") : P.empty("No activity yet")}</div></div>`;
  P.chart(P.$("#tr"), { type: "line", data: { labels: d.trend.map((x) => P.fmtDate(x.date + "T00:00").slice(0, 6)), datasets: [{ data: d.trend.map((x) => x.percentage), borderColor: "#2554e0", backgroundColor: "rgba(37,84,224,.12)", fill: true, tension: .3, pointRadius: 4 }] }, options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { min: 0, max: 100 } } } });
  P.chart(P.$("#pc"), { type: "bar", data: { labels: d.per_course.map((x) => x.code), datasets: [{ data: d.per_course.map((x) => x.percentage), backgroundColor: d.per_course.map((x) => (x.percentage >= 75 ? "#12a150" : "#d42f48")), borderRadius: 6 }] }, options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { min: 0, max: 100 } } } });
  return P.every(el, 30000, () => { if (!document.hidden) route(); });
}

/* ------------------------------------------------------------------ users */
async function aUsers(el) {
  let q = "", role = "";
  el.innerHTML = `<div class="page-head"><div><h1>Manage users</h1><p class="muted">Add, edit or deactivate student, teacher and admin accounts.</p></div>
    <div class="row"><button class="btn secondary" id="bulk">Bulk upload CSV</button><button class="btn" id="add">+ Add user</button></div></div>
    <div class="card"><div class="row"><div class="grow"><label class="sr-only" for="uq">Search</label><input type="search" id="uq" placeholder="Search users..."></div>
      <div><label class="sr-only" for="ur">Role</label><select id="ur"><option value="">All roles</option><option value="STUDENT">Students</option><option value="TEACHER">Teachers</option><option value="ADMINISTRATOR">Admins</option></select></div></div>
      <div class="spacer"></div><div id="ut"></div></div>`;
  const load = async () => {
    const rows = await P.api(`/api/admin/users?q=${encodeURIComponent(q)}&role=${role}`);
    P.$("#ut").innerHTML = rows.length ? `<div class="table-wrap"><table><thead><tr><th>Name</th><th>Role</th><th>Email</th><th>Status</th><th class="right">Actions</th></tr></thead><tbody>
      ${rows.map((u) => `<tr><td><b>${P.esc(u.name)}</b><div class="small muted">${P.esc(u.id)}</div></td><td>${({ STUDENT: "Student", TEACHER: "Teacher", ADMINISTRATOR: "Admin" })[u.role]}</td><td>${P.esc(u.email)}</td>
        <td>${u.active ? '<span class="chip ok">Active</span>' : '<span class="chip bad">Deactivated</span>'}${u.role === "STUDENT" ? (u.face_enrolled ? ' <span class="chip">Face</span>' : "") : ""}</td>
        <td class="right"><button class="btn sm secondary" data-e="${P.esc(u.id)}">Edit</button> <button class="btn sm secondary" data-r="${P.esc(u.id)}">Reset password</button> ${u.active ? `<button class="btn sm danger" data-d="${P.esc(u.id)}" aria-label="Deactivate ${P.esc(u.name)}">Delete</button>` : ""}</td></tr>`).join("")}</tbody></table></div>` : P.empty("No users found");
    const byId = Object.fromEntries(rows.map((u) => [u.id, u]));
    P.$$("[data-e]").forEach((b) => b.onclick = () => userModal(byId[b.dataset.e], load));
    P.$$("[data-r]").forEach((b) => b.onclick = async () => {
      if (!(await P.confirm("Reset password?", `Issue a new temporary password for ${byId[b.dataset.r].name}.`, "Reset", false))) return;
      try { const r = await P.api(`/api/admin/users/${b.dataset.r}/reset-password`, { method: "POST" }); credsModal(byId[b.dataset.r].name, b.dataset.r, r.temp_password); } catch (e) { P.toast(e.message, "error"); }
    });
    P.$$("[data-d]").forEach((b) => b.onclick = async () => {
      if (!(await P.confirm("Delete this user?", `${byId[b.dataset.d].name} will be deactivated and archived. Their attendance history is kept.`, "Delete"))) return;
      try { await P.api(`/api/admin/users/${b.dataset.d}`, { method: "DELETE" }); P.toast("User deactivated and archived", "success"); load(); } catch (e) { P.toast(e.message, "error"); }
    });
  };
  let tm; P.$("#uq").oninput = (e) => { clearTimeout(tm); tm = setTimeout(() => { q = e.target.value; load(); }, 250); };
  P.$("#ur").onchange = (e) => { role = e.target.value; load(); };
  P.$("#add").onclick = () => userModal(null, load);
  P.$("#bulk").onclick = () => bulkModal(load);
  await load();
}

function credsModal(name, id, pw) {
  const m = P.modal(`<h2>Temporary credentials</h2><p class="muted">Share these with ${P.esc(name)} securely. They must choose a new password at first login.</p>
    <div class="card" style="background:var(--surface-2)"><div class="small muted">User ID</div><b>${P.esc(id)}</b><div class="spacer"></div><div class="small muted">Temporary password</div><b style="font-size:1.2rem;font-family:ui-monospace,monospace">${P.esc(pw)}</b></div>
    <div class="actions"><button class="btn secondary" data-copy>Copy</button><button class="btn" data-ok>Done</button></div>`);
  P.$("[data-ok]", m.el).onclick = m.close;
  P.$("[data-copy]", m.el).onclick = () => navigator.clipboard?.writeText(`User ID: ${id}\nPassword: ${pw}`).then(() => P.toast("Copied", "success"), () => P.toast("Copy failed", "error"));
}

function userModal(u, done) {
  const m = P.modal(`<h2>${u ? "Edit user" : "Add user"}</h2><div id="ue"></div>
    <div class="form-grid"><div class="field"><label for="un">Full name</label><input id="un" type="text" value="${P.esc(u?.name || "")}"></div>
    <div class="field"><label for="ue2">Email</label><input id="ue2" type="email" value="${P.esc(u?.email || "")}"></div>
    <div class="field"><label for="ui">User ID ${u ? "" : "(optional)"}</label><input id="ui" type="text" value="${P.esc(u?.id || "")}" ${u ? "disabled" : ""}></div>
    <div class="field"><label for="ur2">Role</label><select id="ur2">${["STUDENT", "TEACHER", "ADMINISTRATOR"].map((r) => `<option value="${r}" ${u?.role === r ? "selected" : ""}>${r[0] + r.slice(1).toLowerCase()}</option>`).join("")}</select></div>
    <div class="field"><label for="ud">Department</label><input id="ud" type="text" value="${P.esc(u?.department || "")}"></div>
    <div class="field"><label for="us">Semester</label><input id="us" type="text" value="${P.esc(u?.semester || "")}"></div></div>
    <div class="actions"><button class="btn secondary" data-c>Cancel</button><button class="btn" data-s>${u ? "Save" : "Create user"}</button></div>`);
  P.$("[data-c]", m.el).onclick = m.close;
  P.$("[data-s]", m.el).onclick = async (e) => {
    const body = { name: P.$("#un", m.el).value, email: P.$("#ue2", m.el).value, role: P.$("#ur2", m.el).value, department: P.$("#ud", m.el).value, semester: P.$("#us", m.el).value };
    try {
      if (u) { await P.busy(e.target, () => P.api(`/api/admin/users/${u.id}`, { method: "PUT", body })); m.close(); P.toast("User updated", "success"); }
      else { const r = await P.busy(e.target, () => P.api("/api/admin/users", { method: "POST", body: { ...body, id: P.$("#ui", m.el).value || null } })); m.close(); credsModal(r.user.name, r.user.id, r.temp_password); }
      done();
    } catch (ex) { P.$("#ue", m.el).innerHTML = `<div class="form-error" role="alert">${P.esc(ex.message)}</div>`; }
  };
}

function bulkModal(done) {
  const m = P.modal(`<h2>Bulk upload users</h2><p class="muted">CSV with columns <code>name,email,role</code> (optional: <code>id,department,semester</code>). Role is STUDENT, TEACHER or ADMINISTRATOR.</p><div id="be"></div>
    <div class="field"><label for="bf">CSV file</label><input type="file" id="bf" accept=".csv,text/csv"></div><div id="bres"></div>
    <div class="actions"><button class="btn secondary" data-c>Close</button><button class="btn" data-s>Upload</button></div>`, { wide: true });
  P.$("[data-c]", m.el).onclick = () => { m.close(); done(); };
  P.$("[data-s]", m.el).onclick = async (e) => {
    const f = P.$("#bf", m.el).files[0]; if (!f) return P.toast("Choose a CSV file", "error");
    const form = new FormData(); form.append("file", f);
    try {
      const r = await P.busy(e.target, () => P.api("/api/admin/users/bulk", { method: "POST", form }));
      P.$("#be", m.el).innerHTML = "";
      P.$("#bres", m.el).innerHTML = `<p><b>${r.created.length}</b> created, <b>${r.errors.length}</b> skipped.</p>
        ${r.created.length ? `<div class="table-wrap"><table><thead><tr><th>ID</th><th>Name</th><th>Temp password</th></tr></thead><tbody>${r.created.map((c) => `<tr><td>${P.esc(c.id)}</td><td>${P.esc(c.name)}</td><td><code>${P.esc(c.temp_password)}</code></td></tr>`).join("")}</tbody></table></div>` : ""}
        ${r.errors.map((x) => `<div class="form-error" style="margin-top:8px">Line ${x.line} (${P.esc(x.email)}): ${P.esc(x.error)}</div>`).join("")}`;
    } catch (ex) { P.$("#be", m.el).innerHTML = `<div class="form-error" role="alert">${P.esc(ex.message)}</div>`; }
  };
}

/* ------------------------------------------------------------------ classes + classrooms */
async function aClasses(el) {
  let tab = "classes";
  el.innerHTML = `<div class="page-head"><div><h1>Manage classes</h1><p class="muted">Create classes, assign teachers, enrol students and set classroom boundaries.</p></div>
    <div class="row"><button class="btn secondary" id="addRoom">+ Classroom</button><button class="btn" id="addClass">+ Class</button></div></div>
    <div class="row" style="margin-bottom:14px"><button class="btn sm" data-tab="classes">Classes</button><button class="btn sm secondary" data-tab="rooms">Classrooms &amp; geofence</button></div><div id="cbody"></div>`;
  const load = async () => {
    const [classes, rooms] = await Promise.all([P.api("/api/admin/classes"), P.api("/api/admin/classrooms")]);
    P.$$("[data-tab]").forEach((b) => b.className = "btn sm " + (b.dataset.tab === tab ? "" : "secondary"));
    if (tab === "classes") {
      P.$("#cbody").innerHTML = classes.length ? `<div class="table-wrap"><table><thead><tr><th>Class</th><th>Teacher</th><th>Schedule</th><th>Classroom</th><th>Students</th><th class="right">Actions</th></tr></thead><tbody>
        ${classes.map((c) => `<tr><td><b>${P.esc(c.code)}</b><div class="small muted">${P.esc(c.name)}</div></td><td>${P.esc(c.teacher)}</td><td>${c.days.join(", ")}<div class="small muted">${c.start}-${c.end}</div></td><td>${P.esc(c.classroom)}</td><td>${c.students.length}</td>
          <td class="right"><button class="btn sm secondary" data-ec="${c.id}">Edit</button> <button class="btn sm danger" data-dc="${c.id}" aria-label="Delete ${P.esc(c.code)}">Delete</button></td></tr>`).join("")}</tbody></table></div>` : `<div class="card">${P.empty("No classes yet", "Create the first class to get started.")}</div>`;
      P.$$("[data-ec]").forEach((b) => b.onclick = () => classModal(classes.find((c) => c.id === b.dataset.ec), rooms, load));
      P.$$("[data-dc]").forEach((b) => b.onclick = async () => {
        if (!(await P.confirm("Delete this class?", "Existing attendance records are kept but the class will no longer appear.", "Delete"))) return;
        try { await P.api(`/api/admin/classes/${b.dataset.dc}`, { method: "DELETE" }); P.toast("Class deleted", "success"); load(); } catch (e) { P.toast(e.message, "error"); }
      });
    } else {
      P.$("#cbody").innerHTML = rooms.length ? `<div class="auto-grid">${rooms.map((r) => `<div class="card"><div class="row" style="justify-content:space-between"><h3>${P.esc(r.name)}</h3><span class="chip">${r.radius} m radius</span></div>
        <p class="muted small" style="margin:4px 0 10px">${P.esc(r.building)} - capacity ${r.capacity}<br>${r.lat.toFixed(5)}, ${r.lng.toFixed(5)}</p>
        <div class="row"><button class="btn sm secondary" data-er="${r.id}">Edit</button><button class="btn sm danger" data-dr="${r.id}">Delete</button></div></div>`).join("")}</div>` : `<div class="card">${P.empty("No classrooms yet")}</div>`;
      P.$$("[data-er]").forEach((b) => b.onclick = () => roomModal(rooms.find((r) => r.id === b.dataset.er), load));
      P.$$("[data-dr]").forEach((b) => b.onclick = async () => {
        if (!(await P.confirm("Delete this classroom?", "Classrooms used by a class cannot be deleted.", "Delete"))) return;
        try { await P.api(`/api/admin/classrooms/${b.dataset.dr}`, { method: "DELETE" }); P.toast("Classroom deleted", "success"); load(); } catch (e) { P.toast(e.message, "error"); }
      });
    }
  };
  P.$$("[data-tab]").forEach((b) => b.onclick = () => { tab = b.dataset.tab; load(); });
  P.$("#addRoom").onclick = () => roomModal(null, async () => { tab = "rooms"; await load(); });
  P.$("#addClass").onclick = async () => classModal(null, await P.api("/api/admin/classrooms"), load);
  await load();
}

async function classModal(c, rooms, done) {
  const [teachers, students] = await Promise.all([P.api("/api/admin/users?role=TEACHER"), P.api("/api/admin/users?role=STUDENT")]);
  if (!rooms.length) return P.toast("Create a classroom first", "error");
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], sel = new Set(c?.students || []);
  const m = P.modal(`<h2>${c ? "Edit class" : "Create class"}</h2><div id="ce"></div>
    <div class="form-grid"><div class="field"><label for="cc">Class code</label><input id="cc" type="text" value="${P.esc(c?.code || "")}" placeholder="UCS503"></div>
      <div class="field"><label for="cn">Class name</label><input id="cn" type="text" value="${P.esc(c?.name || "")}"></div>
      <div class="field"><label for="ct">Teacher</label><select id="ct">${teachers.filter((t) => t.active).map((t) => `<option value="${t.id}" ${c?.teacher_id === t.id ? "selected" : ""}>${P.esc(t.name)}</option>`).join("")}</select></div>
      <div class="field"><label for="cr">Classroom</label><select id="cr">${rooms.map((r) => `<option value="${r.id}" ${c?.classroom_id === r.id ? "selected" : ""}>${P.esc(r.name)}</option>`).join("")}</select></div>
      <div class="field"><label for="cs1">Start</label><input id="cs1" type="time" value="${c?.start || "09:00"}"></div><div class="field"><label for="ce1">End</label><input id="ce1" type="time" value="${c?.end || "10:00"}"></div></div>
    <div class="field"><label>Days</label><div class="checks">${days.map((d) => `<label class="check pill-check"><input type="checkbox" name="day" value="${d}" ${c?.days.includes(d) ? "checked" : ""}> ${d}</label>`).join("")}</div></div>
    <div class="field"><label>Enrolled students (<span id="sc">${sel.size}</span>)</label><input type="search" id="sq" placeholder="Filter students..." style="margin-bottom:8px">
      <div id="sl" style="max-height:170px;overflow:auto;border:1px solid var(--line);border-radius:12px;padding:6px 10px">${students.filter((s) => s.active).map((s) => `<label class="check" style="display:flex;padding:4px 0" data-n="${P.esc((s.name + s.id).toLowerCase())}"><input type="checkbox" value="${P.esc(s.id)}" ${sel.has(s.id) ? "checked" : ""}> ${P.esc(s.name)} <span class="muted small">${P.esc(s.id)}</span></label>`).join("")}</div></div>
    <div class="actions"><button class="btn secondary" data-c>Cancel</button><button class="btn" data-s>${c ? "Save" : "Create class"}</button></div>`, { wide: true });
  P.$("[data-c]", m.el).onclick = m.close;
  P.$("#sq", m.el).oninput = (e) => P.$$("#sl label", m.el).forEach((l) => l.hidden = !l.dataset.n.includes(e.target.value.toLowerCase()));
  P.$("#sl", m.el).onchange = () => P.$("#sc", m.el).textContent = P.$$("#sl input:checked", m.el).length;
  P.$("[data-s]", m.el).onclick = async (e) => {
    const body = { code: P.$("#cc", m.el).value, name: P.$("#cn", m.el).value, teacher_id: P.$("#ct", m.el).value, classroom_id: P.$("#cr", m.el).value, start: P.$("#cs1", m.el).value, end: P.$("#ce1", m.el).value,
      days: P.$$("[name=day]:checked", m.el).map((x) => x.value), students: P.$$("#sl input:checked", m.el).map((x) => x.value) };
    try { await P.busy(e.target, () => P.api(c ? `/api/admin/classes/${c.id}` : "/api/admin/classes", { method: c ? "PUT" : "POST", body })); m.close(); P.toast(c ? "Class updated" : "Class created", "success"); done(); }
    catch (ex) { P.$("#ce", m.el).innerHTML = `<div class="form-error" role="alert">${P.esc(ex.message)}</div>`; }
  };
}

function roomModal(r, done) {
  const start = r || { name: "", building: "", lat: 30.3566, lng: 76.3655, radius: 50, capacity: 60 };
  const m = P.modal(`<h2>${r ? "Edit classroom" : "Add classroom"}</h2><div id="re"></div>
    <div class="form-grid"><div class="field"><label for="rn">Name</label><input id="rn" type="text" value="${P.esc(start.name)}"></div><div class="field"><label for="rb">Building</label><input id="rb" type="text" value="${P.esc(start.building)}"></div>
    <div class="field"><label for="rr">Geofence radius (m)</label><input id="rr" type="number" min="5" max="2000" value="${start.radius}"></div><div class="field"><label for="rcap">Capacity</label><input id="rcap" type="number" min="1" value="${start.capacity}"></div>
    <div class="field"><label for="rla">Latitude</label><input id="rla" type="number" step="any" value="${start.lat}"></div><div class="field"><label for="rlo">Longitude</label><input id="rlo" type="number" step="any" value="${start.lng}"></div></div>
    <div class="row" style="margin-bottom:8px"><button class="btn sm secondary" id="here">${P.icons.pin} Use my location</button><span class="small muted">or click / drag the pin on the map</span></div>
    <div id="map" style="height:240px"></div><div class="actions"><button class="btn secondary" data-c>Cancel</button><button class="btn" data-s>${r ? "Save" : "Add classroom"}</button></div>`, { wide: true });
  const lat = P.$("#rla", m.el), lng = P.$("#rlo", m.el), rad = P.$("#rr", m.el);
  const picker = P.mapPicker(P.$("#map", m.el), { lat: start.lat, lng: start.lng, radius: start.radius, onPick: (a, b) => { lat.value = a.toFixed(6); lng.value = b.toFixed(6); } });
  const sync = () => { if (+lat.value && +lng.value) { picker.set?.(+lat.value, +lng.value); picker.map?.panTo([+lat.value, +lng.value]); } picker.circle?.setRadius(+rad.value || 50); };
  [lat, lng, rad].forEach((i) => i.onchange = sync);
  const close = () => { picker.remove?.(); m.close(); };
  P.$("[data-c]", m.el).onclick = close;
  P.$("#here", m.el).onclick = async () => { try { const p = await P.getPosition(); lat.value = p.lat.toFixed(6); lng.value = p.lng.toFixed(6); sync(); } catch (e) { P.toast(e.message, "error"); } };
  P.$("[data-s]", m.el).onclick = async (e) => {
    const body = { name: P.$("#rn", m.el).value, building: P.$("#rb", m.el).value, lat: +lat.value, lng: +lng.value, radius: +rad.value, capacity: +P.$("#rcap", m.el).value || 60 };
    if (!body.name.trim()) return (P.$("#re", m.el).innerHTML = `<div class="form-error">Please fill all required fields</div>`);
    try { await P.busy(e.target, () => P.api(r ? `/api/admin/classrooms/${r.id}` : "/api/admin/classrooms", { method: r ? "PUT" : "POST", body })); close(); P.toast("Classroom saved", "success"); done(); }
    catch (ex) { P.$("#re", m.el).innerHTML = `<div class="form-error" role="alert">${P.esc(ex.message)}</div>`; }
  };
}
