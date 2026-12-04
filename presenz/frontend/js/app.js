/* App shell: boot, router, login, notifications, profile, shared reports view */
const IDLE_MS = 15 * 60 * 1000;
let cleanup = null, notifTimer = null, idleTimer = null, routeSeq = 0;

const ROLE = {
  STUDENT: { label: "Student", mod: () => P.student, nav: [["", "Home", "home"], ["history", "History", "history"], ["profile", "Profile", "user"]] },
  TEACHER: { label: "Teacher", mod: () => P.teacher, nav: [["", "Dashboard", "home"], ["attendance", "Attendance", "table"], ["reports", "Reports", "report"], ["profile", "Profile", "user"]] },
  ADMINISTRATOR: { label: "Administrator", mod: () => P.admin, nav: [["", "Dashboard", "home"], ["users", "Users", "users"], ["classes", "Classes", "school"], ["reports", "Reports", "report"], ["profile", "Profile", "user"]] },
};

/* ---------------------------------------------------------------- boot */
async function boot() {
  P.token = P.store.get("presenz_token");
  P.onSessionExpired = (msg) => logout(msg || "Please login again", false);
  if (P.token) {
    try { P.user = await P.api("/api/auth/me"); } catch { P.token = null; P.store.del("presenz_token"); }
  }
  window.addEventListener("hashchange", route);
  ["click", "keydown", "touchstart"].forEach((e) => document.addEventListener(e, resetIdle, { passive: true }));
  route();
}

function resetIdle() {
  if (!P.user) return;
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => logout("You were logged out after inactivity", true), IDLE_MS);
}

async function logout(msg, callApi = true) {
  if (callApi && P.token) { try { await P.api("/api/auth/logout", { method: "POST" }); } catch {} }
  P.token = null; P.user = null; P.store.del("presenz_token");
  clearInterval(notifTimer); clearTimeout(idleTimer);
  if (location.hash !== "#/login") location.hash = "#/login"; else route();
  if (msg) setTimeout(() => P.toast(msg), 100);
}

/* ---------------------------------------------------------------- router */
async function route() {
  if (cleanup) { try { cleanup(); } catch {} cleanup = null; }
  P.destroyCharts();
  const parts = (location.hash.replace(/^#\/?/, "") || "").split("/");
  if (!P.user) {
    if (parts[0] !== "login") { location.hash = "#/login"; return; }
    return renderLogin();
  }
  if (parts[0] === "login") { location.hash = "#/"; return; }
  const role = ROLE[P.user.role];
  if (!P.$("#view")) renderShell();
  highlightNav(parts[0]);
  const routes = { ...role.mod().routes, profile: profileView, reports: reportsView };
  const fn = routes[parts[0]];
  // every navigation renders into its own container, so a slow earlier page can never overwrite a newer one
  const myId = ++routeSeq;
  const el = document.createElement("div");
  P.$("#view").replaceChildren(el);
  if (!fn || (parts[0] === "reports" && P.user.role === "STUDENT")) { el.innerHTML = P.empty("Page not found", "Use the menu to get back."); return; }
  el.innerHTML = `<div class="empty">Loading...</div>`;
  try {
    const c = await fn(el, parts.slice(1));
    if (myId !== routeSeq) { if (typeof c === "function") try { c(); } catch {} return; }   // superseded while loading
    if (typeof c === "function") cleanup = c;
  } catch (e) {
    if (myId !== routeSeq) return;
    el.innerHTML = `<div class="card">${P.empty("Unable to load this page", e.message)}<div class="center"><button class="btn secondary" onclick="route()">Try again</button></div></div>`;
  }
  window.scrollTo(0, 0);
}

function renderShell() {
  const role = ROLE[P.user.role];
  const links = role.nav.map(([h, l, i]) => `<a href="#/${h}" data-nav="${h}">${P.icons[i]}<span>${l}</span></a>`).join("");
  P.$("#app").innerHTML = `
    <div class="shell">
      <aside class="sidebar" aria-label="Main navigation">
        <div class="brand"><span class="logo">${P.icons.logo}</span>PRESENZ</div>
        <nav class="nav">${links}</nav>
        <div class="grow"></div>
        <button class="btn ghost" id="logout">${P.icons.out} Log out</button>
      </aside>
      <div class="main">
        <header class="topbar">
          <div class="brand" style="padding:0" ><span class="logo">${P.icons.logo}</span><span class="muted small" style="font-weight:600">${role.label}</span></div>
          <div class="grow"></div>
          <div style="position:relative">
            <button class="icon-btn" id="bell" aria-label="Notifications">${P.icons.bell}<span class="badge-dot" id="bellN" hidden>0</span></button>
            <div class="dropdown" id="notifBox" hidden></div>
          </div>
          <div class="row" style="gap:10px"><div class="avatar" aria-hidden="true">${P.esc(P.initials(P.user.name))}</div>
            <div style="line-height:1.2" class="hide-sm"><b>${P.esc(P.user.name)}</b><div class="muted small">${P.esc(P.user.id)}</div></div></div>
          <button class="icon-btn" id="logout2" aria-label="Log out">${P.icons.out}</button>
        </header>
        <main class="content" id="view"></main>
      </div>
    </div>
    <nav class="bottom-nav" aria-label="Main navigation">${role.nav.map(([h, l, i]) => `<a href="#/${h}" data-nav="${h}">${P.icons[i]}<span>${l}</span></a>`).join("")}</nav>`;
  P.$("#logout").onclick = P.$("#logout2").onclick = () => logout("You have been logged out");
  P.$("#bell").onclick = toggleNotifs;
  document.addEventListener("click", (e) => { if (!e.target.closest("#bell, #notifBox")) P.$("#notifBox")?.setAttribute("hidden", ""); });
  pollNotifs(); clearInterval(notifTimer); notifTimer = setInterval(pollNotifs, 20000);
  resetIdle();
  if (P.user.must_change_password) forcePasswordChange();
}

function highlightNav(h) {
  P.$$("[data-nav]").forEach((a) => { const on = a.dataset.nav === h; a.classList.toggle("active", on); on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
}

/* ---------------------------------------------------------------- notifications */
async function pollNotifs() {
  try {
    const d = await P.api("/api/notifications");
    const n = P.$("#bellN"); if (!n) return;
    n.textContent = d.unread > 9 ? "9+" : d.unread; n.hidden = d.unread === 0;
    P.notifs = d.items;
    if (!P.$("#notifBox").hidden) paintNotifs();
  } catch {}
}
function paintNotifs() {
  const items = P.notifs || [];
  P.$("#notifBox").innerHTML = items.length ? items.map((n) => `<div class="notif ${n.read ? "" : "unread"}"><b>${P.esc(n.title)}</b><span class="muted">${P.esc(n.message)}</span><div class="small muted">${P.fmtDateTime(n.at)}</div></div>`).join("")
    : P.empty("No notifications yet");
}
async function toggleNotifs() {
  const box = P.$("#notifBox");
  if (box.hidden) { await pollNotifs(); paintNotifs(); box.hidden = false; try { await P.api("/api/notifications/read", { method: "POST" }); P.$("#bellN").hidden = true; } catch {} }
  else box.hidden = true;
}

/* ---------------------------------------------------------------- login */
function renderLogin() {
  P.$("#app").innerHTML = `
  <div class="login-wrap">
    <section class="login-hero">
      <div class="row"><span class="logo" style="background:rgba(255,255,255,.2)">${P.icons.logo}</span><b style="font-size:1.4rem">PRESENZ</b></div>
      <h1>Attendance that can't be faked.</h1>
      <p>Two checks in seconds: your face confirms who you are, your location confirms where you are.</p>
      <div class="feature"><i>${P.icons.face}</i> Face recognition, processed on your device</div>
      <div class="feature"><i>${P.icons.pin}</i> GPS geofencing around the classroom</div>
      <div class="feature"><i>${P.icons.report}</i> Live records, reports in PDF and CSV</div>
    </section>
    <section class="login-card"><div class="card">
      <h1>Welcome back</h1><p class="muted">Sign in with your institutional credentials.</p><div class="spacer"></div>
      <form id="loginForm" novalidate>
        <div id="loginErr"></div>
        <div class="field"><label for="ident">Email or User ID</label><input id="ident" type="text" autocomplete="username" placeholder="e.g. 102316073" required></div>
        <div class="field"><label for="pw">Password</label><input id="pw" type="password" autocomplete="current-password" placeholder="Enter password" required></div>
        <div class="row" style="justify-content:space-between;margin-bottom:16px">
          <label class="check"><input type="checkbox" id="remember"> Remember me</label>
          <a href="#" id="forgot">Forgot password?</a>
        </div>
        <button class="btn big" style="min-height:48px;font-size:1rem" id="loginBtn">Login</button>
      </form>
      <div class="demo small muted">Demo accounts (password <b>Presenz@123</b>):<br>
        <button class="btn sm secondary" data-demo="102316073">Student</button>
        <button class="btn sm secondary" data-demo="T1001">Teacher</button>
        <button class="btn sm secondary" data-demo="ADM001">Admin</button></div>
    </div></section>
  </div>`;
  P.$$("[data-demo]").forEach((b) => b.onclick = () => { P.$("#ident").value = b.dataset.demo; P.$("#pw").value = "Presenz@123"; P.$("#pw").focus(); });
  P.$("#forgot").onclick = (e) => { e.preventDefault(); forgotModal(); };
  P.$("#loginForm").onsubmit = async (e) => {
    e.preventDefault();
    const ident = P.$("#ident").value.trim(), pw = P.$("#pw").value;
    const err = P.$("#loginErr");
    if (!ident || !pw) { err.innerHTML = `<div class="form-error" role="alert">Please fill all required fields</div>`; return; }
    try {
      const d = await P.busy(P.$("#loginBtn"), () => P.api("/api/auth/login", { method: "POST", body: { identifier: ident, password: pw, remember: P.$("#remember").checked } }));
      P.token = d.token; P.user = d.user; P.store.set("presenz_token", d.token, P.$("#remember").checked);
      location.hash = "#/"; if (!P.$("#view")) route();
    } catch (ex) { err.innerHTML = `<div class="form-error" role="alert">${P.esc(ex.message)}</div>`; }
  };
}

function forgotModal() {
  const m = P.modal(`<h2>Reset your password</h2><p class="muted">Enter your email or User ID. An administrator will be asked to issue a temporary password.</p>
    <div class="field"><label for="fid">Email or User ID</label><input id="fid" type="text"></div>
    <div class="actions"><button class="btn secondary" data-c>Cancel</button><button class="btn" data-s>Send request</button></div>`);
  P.$("[data-c]", m.el).onclick = m.close;
  P.$("[data-s]", m.el).onclick = async (e) => {
    const v = P.$("#fid", m.el).value.trim(); if (!v) return P.toast("Enter your email or User ID", "error");
    try { const r = await P.busy(e.target, () => P.api("/api/auth/forgot-password", { method: "POST", body: { identifier: v } })); m.close(); P.toast(r.message, "success"); }
    catch (ex) { P.toast(ex.message, "error"); }
  };
}

function forcePasswordChange() {
  const m = P.modal(`<h2>Set a new password</h2><p class="muted">Your password was issued by an administrator. Choose your own to continue.</p><div id="pcErr"></div>
    <div class="field"><label for="p0">Current (temporary) password</label><input id="p0" type="password" autocomplete="current-password"></div>
    <div class="field"><label for="p1">New password (min 8 characters)</label><input id="p1" type="password" autocomplete="new-password"></div>
    <div class="actions"><button class="btn" data-s>Save password</button></div>`);
  m.el.parentElement.onmousedown = null;
  P.$("[data-s]", m.el).onclick = async (e) => {
    try { await P.busy(e.target, () => P.api("/api/auth/change-password", { method: "POST", body: { current_password: P.$("#p0", m.el).value, new_password: P.$("#p1", m.el).value } }));
      P.user.must_change_password = false; m.close(); P.toast("Password updated", "success"); }
    catch (ex) { P.$("#pcErr", m.el).innerHTML = `<div class="form-error">${P.esc(ex.message)}</div>`; }
  };
}

/* ---------------------------------------------------------------- profile (all roles) */
async function profileView(el) {
  const u = P.user, isStudent = u.role === "STUDENT";
  el.innerHTML = `
    <div class="page-head"><div><h1>Profile</h1><p class="muted">${P.esc(ROLE[u.role].label)} account</p></div></div>
    <div class="grid cols-2">
      <form class="card" id="pf"><h2>Your details</h2><div class="spacer"></div>
        <div class="field"><label for="pn">Full name</label><input id="pn" type="text" value="${P.esc(u.name)}" required></div>
        <div class="field"><label>Email</label><input type="text" value="${P.esc(u.email)}" disabled></div>
        <div class="field"><label>User ID</label><input type="text" value="${P.esc(u.id)}" disabled></div>
        <div class="form-grid"><div class="field"><label for="pd">Department</label><input id="pd" type="text" value="${P.esc(u.department)}"></div>
        ${isStudent ? `<div class="field"><label for="ps">Semester</label><input id="ps" type="text" value="${P.esc(u.semester)}"></div>` : ""}</div>
        <button class="btn">Save changes</button></form>
      <div>
        <form class="card" id="pw"><h2>Change password</h2><div class="spacer"></div><div id="pwErr"></div>
          <div class="field"><label for="c0">Current password</label><input id="c0" type="password" autocomplete="current-password"></div>
          <div class="field"><label for="c1">New password (min 8 characters)</label><input id="c1" type="password" autocomplete="new-password"></div>
          <button class="btn secondary">Update password</button></form>
        ${isStudent ? `<div class="card"><h2>Face registration</h2><p class="muted">${u.face_enrolled ? "Your face is registered. Only an encrypted numeric template is stored, never a photo." : "Register your face once so attendance can be verified."}</p>
          <a class="btn ${u.face_enrolled ? "secondary" : ""}" href="#/enroll">${P.icons.face} ${u.face_enrolled ? "Re-register face" : "Register face"}</a></div>` : ""}
      </div>
    </div>`;
  P.$("#pf").onsubmit = async (e) => {
    e.preventDefault();
    try { P.user = await P.api("/api/auth/profile", { method: "PUT", body: { name: P.$("#pn").value, department: P.$("#pd").value, ...(isStudent ? { semester: P.$("#ps").value } : {}) } }); P.toast("Profile updated", "success");
      P.$(".topbar b").textContent = P.user.name; P.$(".topbar .avatar").textContent = P.initials(P.user.name); }
    catch (ex) { P.toast(ex.message, "error"); }
  };
  P.$("#pw").onsubmit = async (e) => {
    e.preventDefault();
    try { await P.api("/api/auth/change-password", { method: "POST", body: { current_password: P.$("#c0").value, new_password: P.$("#c1").value } }); P.toast("Password updated", "success"); e.target.reset(); P.$("#pwErr").innerHTML = ""; }
    catch (ex) { P.$("#pwErr").innerHTML = `<div class="form-error">${P.esc(ex.message)}</div>`; }
  };
}

/* ---------------------------------------------------------------- reports (teacher + admin, UC-03 / story #0010) */
async function reportsView(el) {
  const classes = await P.api("/api/report-options");
  el.innerHTML = `
    <div class="page-head"><div><h1>Reports</h1><p class="muted">Daily, weekly and monthly attendance summaries.</p></div></div>
    <div class="grid" style="grid-template-columns:minmax(260px,340px) 1fr;align-items:start" id="rgrid">
      <form class="card" id="rf">
        <div class="field"><label for="rt">Report type</label><select id="rt"><option value="daily">Daily</option><option value="weekly">Weekly (last 7 days)</option><option value="monthly" selected>Monthly (last 30 days)</option><option value="custom">Custom range</option></select></div>
        <div class="field"><label for="rc">Class</label><select id="rc"><option value="">${P.user.role === "TEACHER" ? "All my classes" : "All classes"}</option>${classes.map((c) => `<option value="${c.id}">${P.esc(c.code)} - ${P.esc(c.name)}</option>`).join("")}</select></div>
        <div class="field" id="dateBox"><label>Date range</label><div class="row" style="flex-wrap:nowrap"><input type="date" id="rs" value="${P.today()}"><span>to</span><input type="date" id="re" value="${P.today()}"></div></div>
        <div class="field"><label>Format</label><div class="checks"><label class="check pill-check"><input type="radio" name="fmt" value="pdf" checked> PDF</label><label class="check pill-check"><input type="radio" name="fmt" value="csv"> CSV</label></div></div>
        <div class="row"><button type="button" class="btn secondary grow" id="prev">Preview</button><button type="button" class="btn success grow" id="gen">Generate</button></div>
      </form>
      <div id="rout"><div class="card">${P.empty("Choose parameters", "Preview shows statistics before you download.")}</div></div>
    </div>`;
  const sync = () => { const t = P.$("#rt").value; P.$("#dateBox").hidden = !(t === "custom" || t === "daily"); P.$("#re").parentElement.style.display = t === "custom" ? "" : "none"; P.$("#rs").previousElementSibling; };
  const body = () => { const t = P.$("#rt").value; return { type: t, course_id: P.$("#rc").value || null, start: P.$("#rs").value || null, end: t === "custom" ? P.$("#re").value : null, format: P.$("input[name=fmt]:checked").value }; };
  P.$("#rt").onchange = sync; sync();
  P.$("#prev").onclick = async (e) => {
    try {
      const r = await P.busy(e.target, () => P.api("/api/reports/preview", { method: "POST", body: body() }));
      P.$("#rout").innerHTML = `
        <div class="card"><div class="row" style="justify-content:space-between"><div><h2>${P.esc(r.scope)}</h2><span class="muted small">${r.start} to ${r.end}</span></div><span class="chip ${r.summary.percentage >= 75 ? "ok" : "bad"}">${r.summary.percentage}% overall</span></div><div class="spacer"></div>
          <div class="grid cols-4"><div class="stat"><b>${r.summary.PRESENT}</b><span>Present</span></div><div class="stat amber"><b>${r.summary.LATE}</b><span>Late</span></div><div class="stat red"><b>${r.summary.ABSENT}</b><span>Absent</span></div><div class="stat"><b>${r.summary.students}</b><span>Students</span></div></div></div>
        <div class="card"><h3>Attendance % per student</h3><div class="chart-box"><canvas id="rch"></canvas></div></div>
        <div class="card"><h3>Student summaries</h3><div class="spacer"></div><div class="table-wrap"><table><thead><tr><th>Student</th><th>P</th><th>L</th><th>A</th><th>Total</th><th>%</th></tr></thead><tbody>
          ${r.students.map((s) => `<tr><td>${P.esc(s.name)}<div class="small muted">${P.esc(s.id)}</div></td><td>${s.present}</td><td>${s.late}</td><td>${s.absent}</td><td>${s.total}</td><td style="min-width:120px"><b>${s.percentage}%</b>${P.bar(s.percentage)}</td></tr>`).join("")}</tbody></table></div></div>`;
      P.destroyCharts();
      P.chart(P.$("#rch"), { type: "bar", data: { labels: r.students.map((s) => s.name.split(" ")[0]), datasets: [{ data: r.students.map((s) => s.percentage), backgroundColor: r.students.map((s) => (s.percentage >= 75 ? "#12a150" : "#d42f48")), borderRadius: 6 }] }, options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { min: 0, max: 100 } } } });
    } catch (ex) { P.$("#rout").innerHTML = `<div class="card">${P.empty(ex.message)}</div>`; }
  };
  P.$("#gen").onclick = async (e) => {
    try {
      const b = body();
      const res = await P.busy(e.target, () => P.api("/api/reports/export", { method: "POST", body: b, raw: true }));
      const blob = await res.blob(), a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = `presenz-report-${P.today()}.${b.format}`; a.click(); URL.revokeObjectURL(a.href);
      P.toast("Report downloaded", "success");
    } catch (ex) { P.toast(ex.message, "error"); }
  };
}

boot();
