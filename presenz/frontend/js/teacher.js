/* Teacher screens: Dashboard, Class attendance (live), manual verification */
P.teacher.routes = { "": tDashboard, attendance: tAttendance };

async function tDashboard(el) {
  const [sum, courses] = await Promise.all([P.api("/api/teacher/summary"), P.api("/api/teacher/courses")]);
  el.innerHTML = `
    <div class="page-head"><div><h1>Welcome, ${P.esc(P.user.name)}</h1><p class="muted">Today's attendance at a glance.</p></div></div>
    <div class="grid cols-4">
      <div class="card stat"><b>${sum.classes}</b><span>My classes</span></div>
      <div class="card stat green"><b>${sum.today.PRESENT + sum.today.LATE}</b><span>Present today</span></div>
      <div class="card stat red"><b>${sum.today.ABSENT}</b><span>Absent today</span></div>
      <div class="card stat ${sum.live ? "amber" : ""}"><b>${sum.live}</b><span>Live sessions</span></div></div>
    <div class="spacer"></div><h2>Assigned classes</h2><div class="spacer"></div>
    <div class="auto-grid">${courses.map((c) => `
      <div class="card ${c.active_session ? "session-card" : ""}"><div class="row" style="justify-content:space-between"><b>${P.esc(c.code)}</b>${c.active_session ? '<span class="chip live">Live</span>' : ""}</div>
        <h3>${P.esc(c.name)}</h3><p class="muted small" style="margin:2px 0 12px">${c.days.join(", ")} ${c.start}-${c.end} - ${P.esc(c.classroom)} - ${c.students} students</p>
        ${c.active_session ? `<p class="small">${c.active_session.marked} of ${c.students} marked - closes ${P.fmtTime(c.active_session.end_time)}</p>
          <div class="row"><a class="btn grow" href="#/attendance/${c.id}">Watch live</a><button class="btn danger" data-end="${c.active_session.id}">End</button></div>`
        : `<div class="row"><button class="btn grow" data-start="${c.id}" data-name="${P.esc(c.code)}">Start attendance</button><a class="btn secondary" href="#/attendance/${c.id}">View</a></div>`}
      </div>`).join("") || `<div class="card">${P.empty("No classes assigned", "Ask an administrator to assign you to a class.")}</div>`}</div>`;
  P.$$("[data-start]", el).forEach((b) => b.onclick = () => startModal(b.dataset.start, b.dataset.name));
  P.$$("[data-end]", el).forEach((b) => b.onclick = async () => {
    if (!(await P.confirm("End this session?", "Students who have not marked attendance will be recorded as absent.", "End session"))) return;
    try { await P.api(`/api/teacher/sessions/${b.dataset.end}/end`, { method: "POST" }); P.toast("Session ended", "success"); route(); } catch (e) { P.toast(e.message, "error"); }
  });
  return P.every(el, 15000, () => { if (!document.hidden) route(); });
}

function startModal(courseId, code) {
  const m = P.modal(`<h2>Start attendance - ${P.esc(code)}</h2><p class="muted">Students inside the classroom geofence can mark attendance until the window closes.</p>
    <div class="form-grid"><div class="field"><label for="wm">Window (minutes)</label><input id="wm" type="number" min="1" max="240" value="15"></div>
    <div class="field"><label for="lm">Late after (minutes)</label><input id="lm" type="number" min="0" max="240" value="5"></div></div>
    <div class="actions"><button class="btn secondary" data-c>Cancel</button><button class="btn" data-s>Start session</button></div>`);
  P.$("[data-c]", m.el).onclick = m.close;
  P.$("[data-s]", m.el).onclick = async (e) => {
    try { await P.busy(e.target, () => P.api("/api/teacher/sessions", { method: "POST", body: { course_id: courseId, window_minutes: +P.$("#wm", m.el).value, late_after_minutes: +P.$("#lm", m.el).value } }));
      m.close(); P.toast("Attendance is open. Students were notified.", "success"); location.hash = "#/attendance/" + courseId; route(); }
    catch (ex) { P.toast(ex.message, "error"); }
  };
}

async function tAttendance(el, [courseId]) {
  const courses = await P.api("/api/teacher/courses");
  if (!courses.length) { el.innerHTML = `<div class="card">${P.empty("No classes assigned")}</div>`; return; }
  courseId = courseId || courses[0].id;
  let day = P.today(), sessionId = null, stopTimer = () => {};
  el.innerHTML = `<div class="page-head"><div><h1>Class attendance</h1><p class="muted">Select a class and date to review who attended.</p></div></div>
    <div class="card"><div class="row"><div style="min-width:220px" class="grow"><label for="cs">Class</label><select id="cs">${courses.map((c) => `<option value="${c.id}" ${c.id === courseId ? "selected" : ""}>${P.esc(c.code)} - ${P.esc(c.name)}</option>`).join("")}</select></div>
      <div><label for="cd">Date</label><input type="date" id="cd" value="${day}"></div><div id="sessSel"></div></div></div><div class="spacer"></div><div id="abody"></div>`;
  const load = async () => {
    try {
      const d = sessionId ? await P.api("/api/teacher/sessions/" + sessionId) : await P.api(`/api/teacher/attendance?course_id=${courseId}&day=${day}`);
      paint(d);
    } catch (e) { P.$("#abody").innerHTML = `<div class="card">${P.empty(e.message)}</div>`; }
  };
  const paint = (d) => {
    const sel = P.$("#sessSel");
    sel.innerHTML = d.sessions.length > 1 ? `<label for="ss">Session</label><select id="ss">${d.sessions.map((s) => `<option value="${s.id}" ${d.session && s.id === d.session.id ? "selected" : ""}>${P.fmtTime(s.start)}${s.active ? " (live)" : ""}</option>`).join("")}</select>` : "";
    if (P.$("#ss")) P.$("#ss").onchange = (e) => { sessionId = e.target.value; load(); };
    if (!d.session) { P.$("#abody").innerHTML = `<div class="card">${P.empty(d.message || "No attendance records for selected date")}</div>`; return; }
    sessionId = d.session.id;
    const c = d.counts, live = d.session.active;
    P.$("#abody").innerHTML = `
      <div class="grid cols-4"><div class="card stat green"><b>${c.PRESENT}</b><span>Present</span></div><div class="card stat amber"><b>${c.LATE}</b><span>Late</span></div>
        <div class="card stat red"><b>${c.ABSENT}</b><span>Absent</span></div><div class="card stat"><b>${c.PENDING}</b><span>Pending</span></div></div>
      <div class="card"><div class="row" style="justify-content:space-between"><div class="row"><h2>${P.esc(d.course.code)} - ${P.fmtDate(d.session.start)}</h2>${live ? '<span class="chip live">Live - updates every 5s</span>' : '<span class="chip">Closed</span>'}</div>
        ${live ? `<button class="btn danger sm" id="endBtn">End session</button>` : ""}</div><div class="spacer"></div>
        <div class="table-wrap"><table><thead><tr><th>Student</th><th>Status</th><th>Time</th><th>Distance</th><th>Method</th><th>Verify</th></tr></thead><tbody>
        ${d.rows.map((r) => `<tr><td>${P.esc(r.name)}<div class="small muted">${P.esc(r.student_id)}</div></td><td>${P.chip(r.status)}</td><td>${P.fmtTime(r.time)}</td>
          <td>${r.distance_m != null ? r.distance_m + " m" : "-"}</td><td class="muted">${({ "FACE+GPS": "Face + GPS", MANUAL: "Manual", AUTO: "System" })[r.method] || "-"}</td>
          <td><select class="manual" data-sid="${P.esc(r.student_id)}" aria-label="Set status for ${P.esc(r.name)}" style="min-height:34px;padding:4px 8px"><option value="">Set...</option><option value="PRESENT">Present</option><option value="LATE">Late</option><option value="ABSENT">Absent</option></select></td></tr>`).join("")}</tbody></table></div></div>
      ${d.flagged.length ? `<div class="card"><h2>Needs attention</h2><p class="muted">Students below 75% attendance in this class.</p>${d.flagged.map((f) => `<div style="margin-top:10px"><div class="row" style="justify-content:space-between"><span>${P.esc(f.name)}</span><b>${f.percentage}%</b></div>${P.bar(f.percentage)}</div>`).join("")}</div>` : ""}`;
    P.$$(".manual").forEach((s) => s.onchange = async () => {
      if (!s.value) return;
      try { await P.api("/api/teacher/attendance/manual", { method: "PUT", body: { session_id: sessionId, student_id: s.dataset.sid, status: s.value } }); P.toast("Attendance updated", "success"); load(); }
      catch (e) { P.toast(e.message, "error"); }
    });
    if (P.$("#endBtn")) P.$("#endBtn").onclick = async () => {
      if (!(await P.confirm("End this session?", "Students who have not marked attendance will be recorded as absent.", "End session"))) return;
      try { await P.api(`/api/teacher/sessions/${sessionId}/end`, { method: "POST" }); P.toast("Session ended", "success"); load(); } catch (e) { P.toast(e.message, "error"); }
    };
    stopTimer(); stopTimer = () => {};
    if (live && el.isConnected) stopTimer = P.every(el, 5000, () => { if (!document.hidden && !document.activeElement?.classList?.contains("manual")) load(); });
  };
  P.$("#cs").onchange = (e) => { courseId = e.target.value; sessionId = null; location.hash = "#/attendance/" + courseId; };
  P.$("#cd").onchange = (e) => { day = e.target.value || P.today(); sessionId = null; load(); };
  await load();
  return () => stopTimer();
}
