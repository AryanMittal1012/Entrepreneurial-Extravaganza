"use strict";
const app = document.querySelector("#app"),
  dialog = document.querySelector("#dialog"),
  content = document.querySelector("#dialog-content");
const brand = "Entrepreneurial Extravangza";
const pageLabels = { "Historical data": "Past Sponsor Contacts & Deals", Documents: "Deck & MoU Generator", Analyst: "AI Analyst Agent" };
const roles = {
  admin: "Organizer",
  head: "Marketing head",
  owner: "Sponsorship secretary",
  finance: "Finance",
  legal: "Signatory",
  volunteer: "Event delivery",
  guest: "Sponsor guest"
};
const stages = ["new", "awaiting reply", "interested", "decision-maker reached", "proposal sent",
  "MoU pending", "signed", "lost", "opted out"
];
const transitions = {
  proposed: ["confirmed", "cancelled"],
  confirmed: ["assigned", "cancelled"],
  assigned: ["in progress", "cancelled"],
  "in progress": ["done", "cancelled"],
  done: [],
  cancelled: []
};
let S = null,
  page = "Overview",
  actions = [],
  modalActions = [],
  buildingModal = false,
  filter = {},
  cursor = 0,
  historyDate = "2025-04-20",
  historical = null,
  conversation = [],
  timeout;
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;"
} [c]));
const rupee = n => n == null ? "Set target" : new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: n % 100 ? 2 : 0
}).format(n / 100);
const when = d => d ? new Date(d.length === 10 ? d + "T12:00:00+05:30" : d).toLocaleDateString("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "Asia/Kolkata"
}) : "Unscheduled";
const can = (...roles) => roles.includes(S.role);
const slot = id => S.slots.find(x => x.id === id);
const deal = id => S.deals.find(x => x.id === id);
const opts = (array, key = "id", name = "name") => array.map(r => [r[key],
  name === "brand" && r.owner && can("head") ? r.brand + " · " + ownerName(r.owner) : r[name]]);
const actionID = () => crypto.randomUUID();

function button(label, fn, cl = "") {
  const list = buildingModal ? modalActions : actions;
  const i = list.push(fn) - 1;
  return '<button type="button" class="' + cl + '" data-fn="' + (buildingModal ? "m" : "p") + i + '">' + esc(
    label) + '</button>'
}

function tag(v) {
  return '<span class="tag ' + (["signed", "Paid", "paid", "executed", "approved", "done"].includes(v) ?
      "good" : ["Overdue", "Due after opening", "Calendar conflict", "lost"].includes(v) ? "warn" : "") +
    '">' + esc(v) + '</span>'
}
const empty = text => '<p class="empty">' + esc(text) + '</p>';
const card = (title, body, tools = "") => '<section class="card"><div class="card-head"><h2>' + esc(title) +
  '</h2><div class="actions">' + tools + '</div></div>' + body + '</section>';
const metrics = rows => '<div class="metrics">' + rows.map(([label, val]) => '<div class="metric"><span>' +
  esc(label) + '</span><strong>' + esc(val) + '</strong></div>').join("") + '</div>';
const table = (heads, rows, msg = "No records in this view.") => rows.length ?
  '<div class="scroll"><table><thead><tr>' + heads.map(h => '<th>' + esc(h) + '</th>').join("") +
  '</tr></thead><tbody>' + rows.map(r => '<tr>' + r.map(v => '<td>' + v + '</td>').join("") + '</tr>').join(
    "") + '</tbody></table></div>' : empty(msg);

function notice(msg) {
  const n = document.querySelector("#notice");
  n.textContent = msg;
  n.className = "on";
  clearTimeout(timeout);
  timeout = setTimeout(() => n.className = "", 6000)
}
async function api(url, data) {
  const r = await fetch(url, data === undefined ? {} : {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": S?.csrf || ""
    },
    body: JSON.stringify(data)
  });
  const out = await r.json();
  if (!r.ok) {
    const e = new Error(out.error || "Request failed");
    e.status = r.status;
    if (r.status === 401 && S) {
      S = null; conversation = []; historical = null; filter = {}; cursor = 0; page = "Overview";
      if (dialog.open) dialog.close();
      gate();
    }
    throw e
  }
  return out
}
async function refresh() {
  const next = await api("/api/state");
  const firstLoad = !S;
  if (S && (next.role !== S.role || next.user !== S.user)) {
    clearAgent();
    conversation = [];
    filter = {};
    cursor = 0;
    historical = null;
    page = "Overview";
    window.history.replaceState(null,"",location.pathname+location.search);
  }
  S = next;
  if (firstLoad && location.hash && location.hash !== "#main") {
    await go(pageFromHash(), false);
    return
  }
  render()
}
async function change(action, data = {}) {
  const r = await api("/api/action", {
    ...data,
    action,
    op: actionID()
  });
  await refresh();
  return r
}

function modal(title, draw) {
  buildingModal = true;
  modalActions = [];
  try {
    content.innerHTML = '<header><h2>' + esc(title) + '</h2>' + button("Close", () => dialog.close()) +
      '</header>' + draw()
  } finally {
    buildingModal = false
  }
  if (!dialog.open) dialog.showModal()
}
const f = (key, label, type = "text", value = "", options = null, required = true) => ({
  key,
  label,
  type,
  value,
  options,
  required
});
const amount = (key, label, value) => f(key, label + " (₹)", "money", value === undefined ? "" : value / 100);
const sel = (key, label, options, value) => f(key, label, "select", value, options);

function field(k) {
  const attrs = ' name="' + esc(k.key) + '" ' + (k.required ? "required " : "");
  let input;
  if (k.type === "select") input = '<select' + attrs + '>' + k.options.map(o => {
    let [v, l] = Array.isArray(o) ? o : [o, o];
    return '<option value="' + esc(v) + '" ' + (String(v) === String(k.value) ? "selected" : "") + '>' +
      esc(l) + '</option>'
  }).join("") + '</select>';
  else if (k.type === "textarea") input = '<textarea' + attrs + '>' + esc(k.value) + '</textarea>';
  else if (k.type === "check") input = '<input type="checkbox" name="' + esc(k.key) + '" ' + (k.value ?
    "checked" : "") + '>';
  else input = '<input type="' + (k.type === "money" ? "number" : k.type) + '"' + attrs + ' value="' + esc(k
    .value) + '" ' + (k.type === "money" ? 'min="0" step="0.01"' : "") + '>';
  return '<label class="field ' + (k.type === "textarea" ? "full" : "") + '">' + esc(k.label) + input +
    '</label>'
}

function form(title, fields, submit, fn, note = "") {
  modal(title, () => '<form id="editform"><div class="form-grid">' + fields.map(field).join("") +
    '</div><p class="legend">' + esc(note) +
    '</p><p class="error" role="alert"></p><div class="controls"><button class="primary" type="submit">' +
    esc(submit) + '</button></div></form>');
  const el = content.querySelector("form");
  el.onsubmit = async e => {
    e.preventDefault();
    const btn = el.querySelector("[type=submit]");
    btn.disabled = true;
    try {
      const data = {};
      for (const k of fields) {
        const i = el.elements.namedItem(k.key);
        data[k.key] = k.type === "money" ? Math.round(Number(i.value) * 100) : k.type === "check" ? i
          .checked : k.type === "file" ? i.files[0] : i.value
      }
      const next = await fn(data);
      if (next) next();
      else {
        dialog.close();
        notice("Saved")
      }
    } catch (err) {
      el.querySelector(".error").textContent = err.message
    } finally {
      btn.disabled = false
    }
  }
}

function simple(action, title, fields, base = {}, save = "Save", note = "") {
  form(title, fields, save, async data => {
    await change(action, {
      ...base,
      ...data
    })
  }, note)
}
const ident = r => ({
  id: r.id,
  version: r.version
});

function download(kind, params = {}) {
  const href = "/api/download?" + new URLSearchParams({
    kind,
    ...params
  });
  modal("Download " + (kind === "doc" ? "document" : kind), () =>
    '<p>Your download contains records available to your current role. Access changes cannot recall a downloaded copy.</p><div class="controls"><a class="button primary" href="' +
    esc(href) + '">Download file</a></div>')
}
async function encoded(file) {
  if (!file || file.size > 5000000) throw Error("Choose a file up to 5 MB");
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(Error("Could not read file"));
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.readAsDataURL(file)
  })
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-fn]");
  if (!b) return;
  const id = b.dataset.fn;
  const fn = (id[0] === "m" ? modalActions : actions)[Number(id.slice(1))];
  b.disabled = true;
  try {
    await fn()
  } catch (err) {
    notice(err.message)
  } finally {
    b.disabled = false
  }
});

function gate() {
  clearAgent();
  actions = [];
  app.innerHTML =
    '<main class="gate"><div class="gate-wrap"><section class="gate-info"><div class="brand"><span class="symbol">E</span>' +
    brand +
    '</div><div><p>Bengaluru · 4–6 December 2026</p><h1>Sponsorship growth center</h1><p>Manage sponsor commitments, collect pre-event payments and coordinate festival delivery.</p></div></section><section class="gate-control"><h2>Reviewer workspace</h2><p>Explore a private, editable simulation with the festival team’s roles.</p>' +
    button("Open reviewer sandbox", async () => {
      await api("/api/demo", {});
      await refresh()
    }, "primary") + '<hr><h2>Team sign in</h2><form id="login">' + field(f("username", "Username")) + field(f(
      "password", "Password", "password")) +
    '<p class="error"></p><button>Sign in</button></form></section></div></main>';
  document.querySelector("#login").onsubmit = async e => {
    e.preventDefault();
    try {
      await api("/api/login", Object.fromEntries(new FormData(e.target)));
      await refresh()
    } catch (err) {
      e.target.querySelector(".error").textContent = err.message
    }
  }
}

function workspace() {
  modal("Workspace settings", () => '<div class="flow">' + (S.demo ? button("Switch reviewer role", () =>
      simple("role", "Switch reviewer role", [sel("role", "Role", Object.entries(roles), S.role)])) +
    button("Change simulation clock", () => simple("clock", "Simulation clock", [f("date", "As-of date",
      "date", S.clock)])) + button("Reset my simulation", () => form("Reset your sandbox", [],
        "Reset my data", async () => {
          clearAgent();
          await change("reset");
          conversation = [];
          page = "Overview";
          render()
        }, "This removes changes in your reviewer workspace and restores the initial scenario."),
      "danger") : "") + button("Sign out", async () => {
    await api("/api/logout", {});
    dialog.close();
    S = null;
    conversation = [];
    filter = {};
    page = "Overview";
    gate()
  }) + '</div>')
}

function nav() {
  return [
    ["Overview", true],
    ["Lead register", can("head", "owner", "finance")],
    ["Finance", can("finance", "head", "owner")],
    ["Campaigns & calendar", !can("guest")],
    ["Inbox & tasks", !can("guest", "admin")],
    ["Documents", can("legal", "head", "finance", "owner")],
    ["Historical data", can("admin", "head", "owner", "finance")],
    ["Administration", can("admin")]
  ].filter(x => x[1]).map(x => x[0])
}
function pageFromHash() {
  return nav().find(name => "#"+encodeURIComponent(name) === location.hash) || "Overview";
}
window.addEventListener("hashchange", () => {
  if (S && location.hash !== "#main") go(pageFromHash(),false).catch(err=>notice(err.message));
});
async function go(name, push = true) {
  if (!nav().includes(name)) name = "Overview";
  if (dialog.open) dialog.close();
  page = name;
  if (push && location.hash !== "#"+encodeURIComponent(name)) {
    window.history.pushState(null,"","#"+encodeURIComponent(name));
  }
  if (name === "Historical data") await loadSponsorDirectory(historyDate);
  render();
  window.scrollTo(0, 0);
  document.querySelector("#main h1")?.focus({preventScroll:true})
}

function render() {
  actions = [];
  if (!nav().includes(page)) page = "Overview";
  const sections = {
    "Overview": overview,
    "Lead register": leads,
    "Finance": finance,
    "Campaigns & calendar": campaigns,
    "Inbox & tasks": inbox,
    "Documents": documents,
    "Historical data": historyPage,
    "Administration": admin
  };
  const body = sections[page]() + extras() + directoryPanels() + financePanels() + workloadPanel();
  app.innerHTML = '<div class="shell"><aside class="side" id="workspace-menu"><div class="brand"><span class="symbol">E</span>' +
    brand + '</div><nav class="nav" aria-label="Workspace navigation">' + workspaceNavigation() +
    '</nav><div class="side-foot"><small>Event operations</small><strong>Bengaluru · December 2026</strong></div></aside><div class="column"><header class="top">' +
    '<button type="button" id="menu-toggle" class="mobile-menu" aria-expanded="false" aria-controls="workspace-menu">'+uiIcon("menu")+' Menu</button>' +
    '<div class="context">Workspace <strong>' + esc(S.demo ? "Reviewer sandbox" : "Live operations") +
    '</strong></div><div class="top-actions">' + tag(roles[S.role]) + button("Workspace settings",
    workspace) + '</div></header><main id="main" class="main"><div class="page-head"><div><h1 tabindex="-1">' + esc(pageTitle(page)) +
    '</h1><p>' + esc(S.demo ? "Reviewer simulation" : "Private operations") + ' · ' + when(S.clock) +
    ' · India time</p></div></div>' + body + '</main></div></div>';
  organizeSections();
  if (page === "Lead register") {
    const register=app.querySelector("#main .card table");
    if (register?.querySelector("th")?.textContent==="Organization") {
      register.classList.add("mobile-register");
      const headers=Array.from(register.tHead.rows[0].cells,cell=>cell.textContent);
      for (const row of register.tBodies[0].rows)
        Array.from(row.cells).forEach((cell,i)=>cell.dataset.label=headers[i]);
    }
  }
  wireWorkspaceMenu();
  syncAgent();
  wireInlineEdits();
  wireSponsorSearch();
  app.querySelectorAll("[data-page]").forEach(a => a.onclick = e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    go(a.dataset.page).catch(err => notice(err.message))
  });
}

function ownerName(id) {
  return S.sponsorship_team?.find(person => person.username === id)?.name || id;
}

function pageTitle(key) {
  if (key === "Lead register" && can("head", "owner")) return can("head") ? "Team lead register" : "My lead register";
  if (key === "Overview" && can("head", "owner")) return can("head") ? "Team dashboard" : "My dashboard";
  return pageLabels[key] || key;
}

function openRegister(owner = "") {
  filter = owner ? {owner} : {};
  cursor = 0;
  activeSections["Lead register"] = "Pipeline";
  return go("Lead register");
}

function sponsorWork() {
  const deals = S.deals.filter(d => !d.archived);
  if (can("owner")) {
    const upcoming = deals.filter(d => !["lost", "opted out"].includes(d.stage))
      .sort((a,b) => (a.due || "9999").localeCompare(b.due || "9999")).slice(0,5);
    return card("My sponsorship follow-ups", table(["Sponsor","Next action","Due"], upcoming.map(d => [
      button(d.brand, () => leadDetail(d), "btn-link"), esc(d.next_action || "Set the next action"), when(d.due)
    ]), "Add your first opportunity to start tracking a sponsor."), button("View my leads", () => openRegister()));
  }
  if (!can("head")) return "";
  const members = new Set([...S.sponsorship_team.map(person => person.username), ...deals.map(d => d.owner)]);
  return card("Team sponsorships", table(["Team member","Active register entries","Signed"], [...members].map(owner => {
    const portfolio = deals.filter(d => d.owner === owner);
    return [button(ownerName(owner), () => openRegister(owner), "btn-link"), esc(portfolio.length),
      esc(portfolio.filter(d => d.stage === "signed").length)];
  })), button("View all leads", () => openRegister()));
}

function overview() {
  const m = S.metrics,
    days = Math.round((Date.parse(S.opening_date) - Date.parse(S.clock)) / 86400000);
  const title = days < 0 ? "Festival delivery & reconciliation" : days <= 7 ? "Final-week rescue board" :
    "Festival readiness";
  const risk = [...S.alerts].sort((a,b)=>b.amount-a.amount)[0];
  const dueTasks = S.tasks.filter(t=>!["cancelled","done"].includes(t.status)&&t.due<=S.clock);
  const quick = [];
  if (can("head","owner")) quick.push(button("Add opportunity",()=>dealForm()));
  if (can("head","owner") && S.deals.length) quick.push(button("Create deck or MoU",()=>docForm()));
  if (can("head","owner") && S.deals.length) quick.push(button("Log conversation",()=>activityForm()));
  return '<section class="hero"><div><p class="sub">'+esc(days>0?days+" days until opening":"Festival operations")+'</p><h2>'+esc(title)+'</h2><p>'+
    esc(risk?risk.title+" · "+rupee(risk.amount)+" outstanding · "+risk.reason:
      dueTasks.length?dueTasks.length+" assigned tasks are due.":"Next checkpoint: "+(S.milestones.find(m=>m.date>=S.clock)?.title||"Sponsor reporting"))+
    '</p></div>'+(risk?button("Review balance",()=>{activeSections.Finance="Collections";return go("Finance")}):dueTasks.length?button("See due tasks",()=>{activeSections["Inbox & tasks"]="Tasks";return go("Inbox & tasks")}):"")+'</section>'+
    (quick.length?'<div class="quick-actions" aria-label="Frequent actions">'+quick.join("")+'</div>':"")+
    sponsorWork() + (m.actual !== undefined ? metrics([
      ["Cash received before opening", rupee(m.actual)],
      ["Signed forecast", rupee(m.forecast)],
      ["Signed outstanding", rupee(m.outstanding)],
      ["Restricted cash received", rupee(m.restricted)]
    ]) + (can("owner") ? "" : card("Collection goal", m.goal ? metrics([
      ["Base goal", rupee(m.goal)],
      ["Remaining cash gap", rupee(Math.max(0, m.goal - m.actual))],
      ["Stretch goal", rupee(m.stretch)]
    ]) : empty("Set target to track the pre-event cash gap."), can("head") ? button("Set target", () =>
      simple("goal", "Approve cash goals", [amount("amount", "Base goal"), amount("stretch",
        "Stretch goal"), f("date", "Effective date", "date", S.clock), f("rationale", "Rationale",
        "textarea")])) : "")) : "") +
    (S.alerts.length ? card("Payment risks", table(["Sponsor", "Balance", "Expected", "Reason"], S.alerts.map(
      a => [sponsorLink(a.deal_id), rupee(a.amount), when(a.due), tag(a.reason)]))) : "") +
    (can("guest") ? card("Shared documents", empty(
      "Open the private document link provided by your sponsor contact.")) : card("Upcoming milestones",
      table(["Date", "Checkpoint"], S.milestones.filter(m => m.date >= S.clock).slice(0, 4).map(m => [when(m
        .date), esc(m.title)]))))
}

function dealForm(d = {}) {
  const signed = d.stage === "signed";
  const fields = [f("brand", "Organization", "text", d.brand), f("sector", "Sector", "text", d.sector, null,
    false), sel("slot", "Package and right", S.slots.map(x => [x.id, x.package + " · " + x.scope]), d
    .slot), sel("campaign", "Acquisition campaign", opts(S.campaigns), d.campaign), sel("stage", "Stage",
    signed ? ["signed"] : stages.filter(x => x !== "signed"), d.stage), amount("amount",
    "Negotiated value", d.amount), f("due", "Next action date", "date", d.due || S.clock), f(
    "next_action", "Next action", "text", d.next_action, null, false), f("source", "Source or introducer",
    "text", d.source, null, false), f("signer", "Signatory", "text", d.signer, null, false), f("contact",
    "Contact", "text", d.contact, null, false), f("consent", "Contact permission", "check", d.consent), f(
    "risk_reason", "Risk reason", "text", d.risk_reason, null, false), f("notes", "Private notes",
    "textarea", d.notes, null, false)];
  if (can("head")) {
    const choices = S.sponsorship_team.map(person => [person.username, person.name]);
    if (d.owner && !choices.some(([id]) => id === d.owner)) choices.push([d.owner, ownerName(d.owner)]);
    fields.unshift(sel("owner", "Sponsorship lead", choices, d.owner || (S.demo ? "head" : S.user)));
  };
  simple(d.id ? "deal_edit" : "deal_create", d.id ? "Edit " + d.brand : "New opportunity", fields, d.id ?
    ident(d) : {}, "Save", can("head") && d.id ? "Changing the sponsorship lead transfers this organization’s opportunities and contacts together." : "")
}

function sponsorLink(id) {
  const opportunity = deal(id);
  return opportunity ? button(opportunity.brand, () => leadDetail(opportunity), "btn-link") : "—"
}

function leadDetail(d) {
  const linked = collection => collection.filter(row => row.deal_id === d.id);
  const docs = linked(S.documents), payments = linked(S.instalments), tasks = linked(S.tasks);
  modal(d.brand, () => metrics([
    ["Negotiated value", rupee(d.amount)],
    ["Sponsorship lead", ownerName(d.owner)],
    ["Stage", d.stage]
  ]) + '<section class="sponsor-next"><h3>Next action</h3><p>'+esc(d.next_action || "No follow-up recorded")+
    (d.due?' · '+when(d.due):'')+'</p></section><div class="controls">' +
    (can("owner", "head") ? button("Log conversation", () => activityForm(d.id),"primary") +
      button("Prepare deck or MoU", () => docForm(d.id)) + button("Edit opportunity", () => dealForm(d)) : "") + '</div>'+
    (payments.length?'<h3>Payment schedule</h3>'+table(["Expected","Outstanding","Status"],payments.map(i=>[when(i.expected),rupee(i.balance),tag(i.risk)])):"")+
    (docs.length?'<h3>Documents</h3>'+table(["Version","Status"],docs.map(v=>[button(v.title+" · v"+v.revision,()=>docView(v),"btn-link"),tag(v.status)])):"")+
    (tasks.length?'<h3>Related tasks</h3>'+table(["Task","Due","Status"],tasks.map(t=>[esc(t.title),when(t.due),tag(t.status)])):"")+
    '<details class="record-details"><summary>Opportunity details</summary>'+table(["Field", "Value"],
      Object.entries(d).filter(([k,v]) => v!=null && v!=="" && !["id","version","amount","stage","owner","next_action","due"].includes(k))
      .map(([k,v])=>[esc(k.replaceAll("_"," ")),esc(v)]))+'</details>')
}

function leads() {
  const keys = Object.keys(filter).filter(k => filter[k]);
  let rows = S.deals.filter(d => !d.archived && keys.every(k => k === "q" ? [d.brand, d.sector, d.stage, d
      .owner, d.id
    ].join(" ").toLowerCase().includes(filter.q.toLowerCase()) : k === "sort" || k === "direction" ||
    String(d[k]) === filter[k]));
  rows.sort((a, b) => filter.sort === "amount" ? b.amount - a.amount : a.brand.localeCompare(b.brand));
  const n = rows.length;
  return card("Opportunity register", '<p class="legend">' + (filter.owner ? esc(ownerName(filter.owner)) + ' · ' : '') + n + ' opportunities · ' + new Set(rows.map(r => r
      .brand)).size + ' organizations</p>' + table(["Organization", "Sponsorship lead", "Package", "Stage",
      "Negotiated", "Next action"
    ], rows.slice(cursor, cursor + 25).map(d => [button(d.brand, () => leadDetail(d), "btn-link"), esc(ownerName(d.owner)), esc(slot(d.slot)?.package), tag(d.stage) + (d.payment_status ? "<br>"+tag(d.payment_status) : ""), rupee(d.amount), nextActionCell(d)
    ])) + '<div class="controls">' + (cursor ? button("Previous", () => {
      cursor -= 25;
      render()
    }) : "") + (n > cursor + 25 ? button("Next", () => {
      cursor += 25;
      render()
    }) : "") + '</div>', button("Filter & sort", () => form("Register filters", [f("q", "Search", "text",
      filter.q, null, false), sel("stage", "Stage", [
      ["", "All stages"], ...stages
    ], filter.stage), ...(can("head") ? [sel("owner", "Sponsorship lead", [
      ["", "Whole team"], ...[...new Set(S.deals.map(d => d.owner))].map(id => [id, ownerName(id)])
    ], filter.owner)] : []), sel("sort", "Sort by", [
      ["brand", "Organization"],
      ["amount", "Highest amount"]
    ], filter.sort)], "Apply filters", async data => {
      filter = data;
      if (data.sort === "amount") filter.direction = "desc";
      cursor = 0;
      render()
    })) + button("Export view", () => download("leads", filter)) + (can("head", "owner") ? button(
      "New opportunity", () => dealForm(), "primary") + button("Import workbook", importForm) : "")) +
    card("Package inventory", table(["Package", "Scoped right", "List value", "Allocation"], S.slots.map(
      x => [esc(x.package), esc(x.scope), rupee(x.price_paise), tag(x.award ? "Awarded" : x.hold_until >=
        S.clock ? "Tentative hold" : "Available")])))
}

function importForm() {
  form("Import opportunities", [f("file", "Edited XLSX workbook", "file")], "Preview changes", async p => {
    const r = await change("import_preview", {
      file: await encoded(p.file)
    });
    return () => modal("Import preview", () => '<p>' + r.rows.length + ' changed rows · ' + r.errors
      .length + ' validation errors</p>' + table(["Action", "Opportunity"], r.rows.slice(0, 50).map(
        x => [esc(x.action), esc(x.brand || x.id)])) + table(["Row", "Field", "Issue"], r.errors.map(
        x => [esc(x.row), esc(x.field), esc(x.error)]), "All rows passed validation.") +
      '<div class="controls">' + (r.errors.length ? button("Download errors", () => download(
      "errors", {
        id: r.id
      })) : button("Apply changes", async () => {
        await change("import_commit", {
          id: r.id
        });
        dialog.close();
        notice("Import committed")
      }, "primary")) + '</div>')
  });
  const a = document.createElement("a");
  a.href = "/api/download?kind=template";
  a.textContent = "Download editable template";
  content.querySelector("form").prepend(a)
}

function finance() {
  const m = S.metrics,
    write = can("finance");
  return metrics([
      ["Pre-event cash", rupee(m.actual)],
      ["Unrestricted after costs", rupee(m.unrestricted)],
      ["Restricted cash", rupee(m.restricted)],
      ["Weighted open pipeline", rupee(m.weighted)]
    ]) +
    card("Instalments", '<p class="legend">Opening cutoff ' + esc(S.opening_at) +
      '. Overdue instalments require a revised expectation.</p>' + table(["Opportunity", "Allocation",
        "Expected", "Unpaid", "Risk", "Actions"
      ], S.instalments.map(i => [sponsorLink(i.deal_id), i.restricted ? "Winner purse" :
        "Festival fee", when(i.expected), rupee(i.balance), tag(i.risk), write && i.balance ? button(
          "Revise date", () => simple("due", "Revise expected payment", [f("expected", "Expected date",
            "date", i.expected)], ident(i))) + " " + button("Post receipt", () => simple("receipt",
          "Record payment", [amount("amount", "Received", i.balance), f("date", "Receipt date", "date",
            S.clock), f("reason", "Reference or note", "text", "", null, false)], ident(i),
          "Post receipt")) : "—"
      ])), write ? button("Export budget XLSX", () => download("budget")) : "") +
    card("Receipt ledger", table(["Opportunity", "Date", "Payment or reversal", "Action"], S.receipts.map(
      r => [sponsorLink(r.deal_id), when(r.date), rupee(r.amount), write && r.amount > 0 ? button(
        "Reverse", () => simple("refund", "Reverse all or part of a receipt", [amount("amount",
            "Reversal"), f("date", "Posting date", "date", S.clock), f("reason", "Reason",
          "textarea")], ident(r), "Post reversal")) : "—"]))) +
    card("Expenses and commitments", table(["Expense", "Campaign", "Amount", "Stage", "Action"], S.expenses
      .map(e => [esc(e.title), esc(S.campaigns.find(c => c.id === e.campaign)?.name), rupee(e.amount), tag(e
        .status), write && e.status !== "paid" ? button("Update", () => expenseForm(e)) : "—"])), button(
      write ? "New expense" : "Request spend", () => expenseForm())) +
    (S.projects.length ? card("Projects and direct grants", table(["Project", "Funding route", "Proposed",
      "Organizer receipts", "Status"
    ], S.projects.map(p => [esc(p.name), esc(p.category), rupee(p.amount), rupee(p.received), write ?
      button(p.status, () => simple("project", "Update " + p.name, [sel("status", "Status", [
        "Proposed", "Approved", "Disbursed", "Closed"
      ], p.status), ...(p.category === "CSR" ? [amount("received", "Project cash received", p
        .received)] : [])], ident(p))) : tag(p.status)
    ]))) : "")
}

function expenseForm(e = {}) {
  simple("expense", "Expense authorization", [f("title", "Expense", "text", e.title), amount("amount",
      "Amount", e.amount), sel("campaign", "Campaign", opts(S.campaigns), e.campaign), sel("status",
      "Status", can("finance") ? ["requested", "committed", "paid"] : ["requested"], e.status)], e.id ?
    ident(e) : {})
}

function campaigns() {
  return (S.campaigns.length ? '<div class="twocol">' + S.campaigns.map(c => card(c.name, '<p>' + esc(c
      .rule) + '</p><p><strong>Decision guidance</strong> ' + esc(c.advice) + '</p>' + metrics([
        ["Budget", rupee(c.budget)],
        ["Cash received", rupee(c.cash)]
      ]) + '<p>' + c.proposals + ' open proposals · ' + c.sample + ' visible opportunities · ' + rupee(c
        .spend) + ' spent</p>' + (c.decision ? '<p><strong>Latest decision</strong> ' + esc(c.decision) +
        '</p>' : ""), can("head") ? button("Add evidence", () => signalForm(c)) + button(
        "Record decision", () => simple("campaign", c.name, [f("decision", "Decision and rationale",
          "textarea", c.decision)], ident(c))) : "")).join("") + '</div>' : "") + card("Festival checkpoints",
      table(["Date", "Checkpoint", "Schedule"], S.milestones.map(m => [when(m.date), esc(m.title), tag(m
        .date < S.clock ? "Past checkpoint" : m.date === S.clock ? "Today" : "Upcoming")]))) +
    (can("head", "finance", "admin") ? card("Calendar exceptions", table(["Calendar or recipient",
      "Unavailable", "Source", "Verified"
    ], S.calendar.map(c => [esc(c.owner), when(c.date), esc(c.source), when(c.verified)])), button(
      "Add closure", () => simple("calendar", "Add calendar exception", [f("owner",
        "Recipient address, finance, organizer or all"), f("date", "Closed date", "date", S.clock), f(
        "source", "Source of closure"), f("jurisdiction", "Jurisdiction", "text", "", null, false), f(
        "timezone", "Time zone", "text", "Asia/Kolkata")])) + button("Recalculate reminders",
async () => {
      const r = await change("recalculate");
      notice(r.changed + " escalations recorded")
    })) : "")
}

function activityForm(id) {
  simple("activity", "Log conversation", [sel("deal_id", "Opportunity", opts(S.deals, "id", "brand"), id),
    sel("channel", "Channel", ["email", "call", "LinkedIn", "referral", "meeting"]), sel("outcome",
      "Outcome", ["outgoing", "positive", "neutral", "declined", "wrong contact", "out of office",
        "bounce", "opt-out", "already paid"
      ]), f("date", "Interaction date", "date", S.clock), f("return_date",
      "Return date for out of office", "date", "", null, false), f("excerpt", "Approved excerpt",
      "textarea", "", null, false)
  ], {}, "Record interaction", "Manual inbox. Outgoing entries document contact that already took place.")
}

function inbox() {
  return card("Team tasks", table(["Task", "Owner", "Deadline", "Status", "Action"], S.tasks.map(t => [esc(t
      .title) + (t.task_budget !== undefined ? "<br><small>Authorized budget " + rupee(t
      .task_budget) + "</small>" : ""), esc(t.owner), when(t.due), tag(t.status) + (t.escalated ?
      " · escalated" : ""), transitions[t.status]?.length ? button("Update", () => form("Update task",
      [sel("status", "Next status", [...transitions[t.status], "snooze"]), f("due", "Snooze until",
        "date", t.due), f("reason", "Snooze reason", "text", "", null, false)], "Save task",
      async data => {
          await change("task_update", {
            ...ident(t),
            ...data
          })
        })) : "—"])), can("head", "owner", "finance") && S.deals.length ? button("Propose task", () =>
      simple("task", "New task", [sel("deal_id", "Opportunity", opts(S.deals, "id", "brand")), f("title",
        "Task"), f("owner", "Assignee", "text", S.demo ? "finance" : S.user), f("due", "Deadline",
        "date", S.clock)])) : "") +
    (can("head", "owner") ? card("Manual inbox", '<p class="legend">Threaded conversations · ' + (S.demo ?
        "synthetic inbox" : "manual entry") + '</p>' + Object.entries(Object.groupBy ? Object.groupBy(S
        .activities, r => r.thread) : S.activities.reduce((a, r) => ((a[r.thread] ??= []).push(r), a),
        Object.create(null))).map(([k, group]) => '<details><summary>' + esc(deal(group[0].deal_id)
        ?.brand) + ' · ' + esc(group[0].contact) + ' (' + group.length + ')</summary>' + table(["Date",
          "Channel", "Outcome", "Approved excerpt"
        ], group.map(a => [when(a.date), esc(a.channel), tag(a.outcome), esc(a.excerpt)])) + '</details>')
      .join("") + (S.activities.length ? "" : empty("No logged conversations.")), S.deals.length ? button(
        "Log interaction", () => activityForm()) : "") : "")
}
const docLabels = {
  audience: "Sponsor audience",
  objective: "Business objective",
  deliverables: "Duties, assets and dates",
  milestones: "Payment milestones",
  prize_recipient: "Prize recipient",
  disbursement_route: "Disbursement route",
  organizer_name: "Organizer legal name",
  organizer_address: "Organizer address",
  organizer_signatory: "Organizer signatory and title",
  sponsor_name: "Sponsor legal name",
  sponsor_address: "Sponsor address",
  sponsor_signatory: "Sponsor signatory and title",
  scope: "Scope and exclusivity",
  exclusive_categories: "Exclusive categories (comma-separated, e.g. banking)",
  tax_treatment: "Finance-approved tax treatment",
  cancellation_terms: "Cancellation and change terms",
  reporting: "Reporting obligations",
  permitted_marks: "Permitted marks",
  schedule: "Optional structured instalments (JSON array, integer paise)",
  assigned_signatory: "Assigned signatory username"
};

function docForm(id) {
  form("Prepare a document", [sel("deal_id", "Opportunity", opts(S.deals, "id", "brand"), id), sel("kind",
    "Document type", [
      ["deck", "Sponsorship deck"],
      ["csr", "CSR project deck"],
      ["agreement", "Memorandum of understanding"]
    ])], "Continue", async base => {
    if (base.kind === "agreement") {
      const draft = await api("/api/agreement-fill", {deal_id:base.deal_id});
      return () => agreementEditor(base, draft);
    }
    return () => deckGuide(base);
  })
}

function docView(d) {
  modal(d.title, () => '<p>Revision ' + d.revision + ' · ' + tag(d.status) + '</p>' + (d.missing.length ?
      '<p class="legend">Missing ' + esc(d.missing.map(x => docLabels[x] || x).join(", ")) + '</p>' : "") +
    d.preview.map(v => '<details><summary>' + esc(v.title) + '</summary><p>' + v.lines.map(esc).join(
      "<br>") + '</p></details>').join("") + '<div class="controls">' + ["pdf", d.kind === "deck" ? "pptx" :
      "docx", ...(d.status === "executed" ? ["executed"] : [])
    ].map(fmt => button(fmt.toUpperCase(), () => download("doc", {
      id: d.id,
      fmt
    }))).join("") +
    (((can("head") && ["prepared", "approved"].includes(d.status)) || (can("finance") && d.status ===
      "commercial reviewed") || (can("legal") && d.status === "finance reviewed")) ? button(d.status ===
      "approved" ? "Record as sent" : "Approve version", async () => {
        await change("approve", ident(d));
        dialog.close();
        notice("Document advanced")
      }) : "") +
    (can("head") && ["approved", "sent", "executed"].includes(d.status) ? button("Create private link",
      async () => {
        const r = await change("share", ident(d));
        modal("Private share · expires in 24 hours", () =>
          '<label class="field">Sponsor URL<input readonly value="' + esc(location.origin + r.url) +
          '"></label>')
      }) + button("Revoke links", async () => {
      await change("revoke", ident(d));
      dialog.close();
      notice("Links revoked")
    }) : "") +
    (can("legal") && d.status === "sent" ? button("Verify execution", () => form(
      "Record verified execution", [f("file", "PDF signed by both parties", "file")],
      "Verify and award inventory", async p => {
        await change("execute", {
          ...ident(d),
          file: await encoded(p.file)
        })
      }, "Confirm that both authorized signatories executed this attachment.")) : "") + '</div>')
}

function documents() {
  return card("Document versions", table(["Document", "Sponsor", "Revision", "Approval state", "Created"], S.documents
    .map(d => [button(d.title, () => docView(d), "btn-link"), sponsorLink(d.deal_id), esc(d.revision), tag(d.status), when(d
      .created)])), can("head", "owner") && S.deals.length ? button("Generate document", () => docForm(),
    "primary") : "")
}
async function evidence(sheet = "Field guide", q = "", offset = 0) {
  const r = await api("/api/evidence?" + new URLSearchParams({
    sheet,
    q,
    offset
  }));
  modal(sheet, () => '<p class="legend">' + r.total + ' matching source records</p>' + r.rows.map(row =>
    '<details><summary>' + esc(row.record_id) + ' · source row ' + esc(row.source_row) + '</summary>' +
    table(["Field", "Source value"], Object.entries(row).map(([k, v]) => [esc(k), esc(v)])) +
    '</details>').join("") + '<div class="controls">' + (offset > 0 ? button("Previous", () => evidence(
    sheet, q, Math.max(0, offset - 100))) : "") + (offset + 100 < r.total ? button("Next", () =>
    evidence(sheet, q, offset + 100)) : "") + '</div>')
}

function historyPage() {
  if (!historical) return empty("Loading historical source…");
  const h = historical;
  return sponsorWorkbench() + card("CampusFest 2025 benchmark", '<p>Immutable synthetic benchmark through ' + when(historyDate) +
      '. Historical goals count brands and partnerships.</p>' + metrics([
        ["Currently qualified", h.qualified],
        ["Qualified goal", h.qualified_goal ?? "Unavailable"],
        ["Confirmed partnerships", h.confirmed],
        ["Confirmed cash-type value", h.cash_inr == null ? "Unavailable" : rupee(h.cash_inr * 100)]
      ]) + '<p>Collected cash is unavailable. Confirmed in-kind support totals ' + rupee(h.in_kind_inr *
      100) + '.</p>', button("Change snapshot", () => form("End-of-day snapshot", [f("date",
        "Date in Asia/Kolkata", "date", historyDate)], "Load snapshot", async p => {
        await loadSponsorDirectory(p.date);
        render()
      })) + button("Import audit", sourceAudit) + button("Source guidance", () => evidence("Read me")) + button("Search source", async () => {
        const m = await api("/api/manifest");
        form("Search workbook", [sel("sheet", "Worksheet", Object.keys(m.sheets), "Field guide"), f("q",
          "Search terms", "text", "", null, false)], "Show evidence", async p => {
          await evidence(p.sheet, p.q);
          return () => {}
        })
      }) + (can("head", "admin") ? button("Source workbook", () => download("source")) : "")) +
    card("Campaign evidence", table(["Source campaign", "Events", "Attempts", "Distinct contacts",
      "Linked replies / sent"
    ], h.campaigns.map(c => [esc(c.campaign_name), esc(c.events), esc(c.attempts), esc(c.contacts), c
      .replied_outbound_attempts + " / " + c.outbound_attempts
    ]))) +
    card("Stage conversion", table(["Observed transition", "Reached later stage", "Eligible cohort"], h
      .stage_conversion.map(c => [esc(c.from_stage + " → " + c.to_stage), esc(c.numerator), esc(c
        .denominator)])))
}

function showEvidence(r) {
  if (r.kind === "analysis_summary") {
    modal(r.label, () => table(["Measure","Value"], Object.entries(r.facts).map(([key,value]) =>
      [esc(key.replaceAll("_"," ")),esc(typeof value === "object" ? JSON.stringify(value) : value)])));
    return
  }
  const row = S[r.kind]?.find(x => x.id === r.record_id);
  if (!row) {
    notice("Evidence unavailable in current role");
    return
  }
  modal("Record evidence", () => table(["Field", "Value"], Object.entries(row).filter(([k, v]) => typeof v !==
    "object").map(([k, v]) => [esc(k), esc(v)])))
}

function admin() {
  return S.demo ? card("Reviewer administration", empty(
    "Live membership management is available to organizers in the operational workspace.")) : card(
    "Workspace members", table(["Username", "Role", "Access", "Action"], S.members.map(m => [esc(m
      .username), esc(roles[m.role]), m.active ? "Active" : "Removed", m.active && m.username !== S
      .user ? button("Change role", () => simple("member_role", "Change member role", [sel("role",
        "Role", Object.entries(roles), m.role)], {
        id: m.id,
        previous: m.role
      })) + button("Remove access", () => simple("remove_member", "Remove member", [], {
        id: m.id
      }, "Remove access", "Access ends on the next request.")) : "—"
    ])), button("Add member", () => simple("member", "Create team login", [f("username", "Username"), sel(
      "role", "Role", Object.entries(roles)), f("password",
      "Initial password (12 characters minimum)", "password")], "", "Create login")))
}
(async () => {
  try {
    await refresh()
  } catch (err) {
    if (err.status === 401) gate();
    else {
      app.textContent = err.message;
      notice(err.message)
    }
  }
})();

function extras() {
  if (page === "Overview" && S.reminders.length) return card("Action queue", table(["Reason", "Owner",
    "Deadline", "Next action", "Status"
  ], S.reminders.map(a => [esc(a.reason), esc(a.owner), when(a.due), esc(a.next_action), button(a
    .status, () => simple("alert_update", "Review alert", [sel("status", "Action", [
      "acknowledged", "snoozed"
    ]), f("reason", "Reason"), f("until", "Snooze until", "date", S.clock)], ident(a)))])));
  if (page === "Administration") return card("Correspondence retention", empty(S.retention.days ?
      "Approved content retention: " + S.retention.days + " days." : "No retention period configured."),
    button("Set retention policy", () => form("Retention policy", [f("days",
      "Retain excerpts and message bodies for days", "number", S.retention.days || 90), f("reason",
      "Policy reference")], "Apply policy", async p => {
      await change("retention", {
        ...p,
        days: Number(p.days),
        version: S.retention.version
      })
    }))) + card("Festival opening", empty(S.opening_at), button("Configure opening", () => simple(
    "event_opening", "Opening instant", [f("opening", "ISO date and time with UTC offset", "text", S
      .opening_at), f("reason", "Reason")], {
      version: S.event_version
    })));
  if (page === "Lead register") {
    const saved = card("Saved views", S.saved_views.length ? S.saved_views.map(v => button(v.name, () => {
      filter = {
        ...v.filters
      };
      cursor = 0;
      render()
    })).join(" ") : empty("Save the current filters for your next visit."), button("Save this view", () =>
      simple("save_view", "Name this view", [f("name", "View name")], {
        filters: filter
      })));
    if (!can("head", "owner") || !S.deals.length) return saved;
    return saved + card("Closed opportunities", table(["Organization", "Sponsorship lead", "Stage", "Archive"], S.deals.filter(
      d => ["lost", "opted out"].includes(d.stage)).map(d => [esc(d.brand), esc(ownerName(d.owner)), tag(d.stage), d.archived ?
      "Archived" : button("Archive", () => simple("archive", "Archive opportunity", [f("reason",
        "Reason")], ident(d)))
    ]))) + card("Inventory operations",
      '<p class="legend">A tentative hold expires after five working days. Competing proposals can remain open until signing.</p>',
      button("Place a hold", () => form("Tentative right", [sel("deal_id", "Opportunity", opts(S.deals
          .filter(x => !["signed", "lost"].includes(x.stage)), "id", "brand"))], "Reserve temporarily",
        async p => {
          const sl = slot(deal(p.deal_id).slot);
          await change("hold", {
            ...p,
            ...ident(sl)
          })
        })) +
      (can("head") ? button("Cancel opportunity", () => form("Cancel a sponsorship", [sel("id",
        "Opportunity", opts(S.deals.filter(x => x.stage !== "lost"), "id", "brand")), f("reason",
        "Cancellation reason", "textarea")], "Release right and open finance review", async p => {
        await change("cancel_deal", {
          ...p,
          version: deal(p.id).version
        })
      })) : ""))
  }
  if (page === "Finance" && can("finance")) {
    const unpaid = S.instalments.filter(x => x.balance > 0);
    return card("Finance controls",
      '<p class="legend">A split receipt posts all allocations in one transaction. Budget revisions preserve the original campaign envelope.</p>',
      button("Revise campaign budget", () => form("Revise campaign budget", [sel("id", "Campaign", opts(S
          .campaigns)), amount("budget", "Revised budget"), f("reason", "Rationale")], "Revise budget",
        async p => {
          await change("campaign_budget", {
            ...p,
            version: S.campaigns.find(c => c.id === p.id).version
          })
        })) +
      (unpaid.length > 1 ? button("Split receipt", () => form("Allocate a receipt", [amount("amount",
        "Gross receipt"), f("date", "Posting date", "date", S.clock), f("reason", "Reference",
        "text", "", null, false), ...unpaid.map(i => amount("line_" + i.id, deal(i.deal_id).brand +
        " · " + (i.restricted ? "purse" : "fee"), 0))], "Post allocations", async p => {
        const lines = unpaid.filter(i => p["line_" + i.id] > 0).map(i => ({
          ...ident(i),
          amount: p["line_" + i.id]
        }));
        await change("receipt_split", {
          amount: p.amount,
          date: p.date,
          reason: p.reason,
          lines
        })
      })) : ""))
  }
  if (page === "Campaigns & calendar" && can("head", "admin", "finance")) {
    return card("Working calendars", table(["Calendar", "Time zone", "Office hours", "Weekend days"], S
      .calendars.map(v => [esc(v.owner), esc(v.timezone), esc(v.start) + "–" + esc(v.end), esc(v.weekends
        .map(n => ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][n]).join(", "))])), button(
      "Configure calendar", () => form("Working hours", [f("owner", "Calendar name or recipient"), f(
        "timezone", "IANA time zone", "text", "Asia/Kolkata"), f("start", "Office opens", "time",
        "10:00"), f("end", "Office closes", "time", "18:00"), f("weekends",
        "Weekend days (Monday = 0)", "text", "5,6", null, false)], "Save calendar", async p => {
        const old = S.calendars.find(x => x.owner === p.owner);
        await change("calendar_settings", {
          ...p,
          weekends: p.weekends === "" ? [] : p.weekends.split(",").map(Number),
          version: old?.version
        })
      })))
  }
  if (page === "Inbox & tasks" && can("head", "owner")) {
    const signed = S.deals.filter(d => d.stage === "signed");
    return card("Outbound review", table(["Subject", "Recipient", "State", "Next step"], S.messages.map(m => {
        const next = {
          draft: ["Submit for review", "review_message"],
          "in review": ["Approve draft", "approve_message"],
          approved: [S.demo ? "Simulate send" : "Authorize send", "send_message"]
        } [m.status];
        return [esc(m.subject), esc(m.address), tag(m.status), next && (next[1] !== "approve_message" ||
          can("head")) ? button(next[0], () => simple(next[1], next[0], [], ident(m), next[0], m
          .body)) : "—"]
      })), S.deals.length ? button("Draft email", () => simple("draft_message", "Draft email", [sel(
          "deal_id", "Opportunity", opts(S.deals, "id", "brand")), f("address",
          "Permitted contact email", "email"), f("subject", "Subject"), f("body", "Message",
        "textarea")])) : "") +
      (signed.length ? card("Sponsor deliverables", empty(
        "Assign approved artwork, print, stage or reporting duties to the delivery team."), button(
        "Assign deliverable", () => simple("asset_task", "Sponsor deliverable", [sel("deal_id",
          "Signed sponsor", opts(signed, "id", "brand")), f("title", "Approved duty"), f("owner",
          "Assignee", "text", S.demo ? "volunteer" : ""), f("due", "Delivery deadline", "date", S
          .clock)]))) : "")
  }
  if (page === "Inbox & tasks" && can("volunteer")) return card("Task export", empty(
    "Download the tasks assigned to your delivery role."), button("Download assigned tasks", () =>
    download("leads")));
  return ""
}

function signalForm(c) {
  const cohort = S.deals.filter(d => d.campaign === c.id);
  if (!cohort.length) {
    notice("Assign an opportunity to this campaign first");
    return
  }
  simple("signal", "Campaign evidence", [sel("deal_id", "Opportunity", opts(cohort, "id", "brand")), sel(
    "signal", "Observed result", Object.keys(c.signals)), f("date", "Observed on", "date", S.clock), f(
    "source", "Evidence reference")]);
}

function directoryPanels() {
  if (page === "Inbox & tasks" && can("finance") && S.tasks.length) return card("Task budget grants", empty(
    "Grant a time-limited budget to the assignee of a delivery task."), button("Grant budget", () =>
    form("Task budget grant", [sel("id", "Task", opts(S.tasks, "id", "title")), amount("budget",
      "Permitted budget"), f("until", "Grant expires", "date", S.clock)], "Grant budget", async p => {
      await change("task_budget_grant", {
        ...p,
        version: S.tasks.find(t => t.id === p.id).version
      })
    })));
  if (page === "Lead register") return card(can("finance") ? "Billing contacts" : "Organization contacts",
    table(["Contact", "Address", "Owner", "Channel", "Preference"], S.contacts.map(c => [esc(c.name), esc(
      c.address), esc(c.owner), esc(c.preferred), tag(c.permission ? "Permitted" : "Unconfirmed")])), can(
      "owner", "head") && S.deals.length ? button("Add contact", () => simple("contact",
      "Organization contact", [sel("deal_id", "Organization / opportunity", opts(S.deals, "id",
        "brand")), f("name", "Contact name"), f("address", "Address or handle"), sel("preferred",
        "Preferred channel", ["email", "call", "LinkedIn", "referral", "none"]), f("billing",
        "Authorized billing contact", "check"), f("permission", "Permission recorded", "check")])) : "");
  if (page === "Inbox & tasks" && can("head")) return card("Incoming message matching", table(["Sender",
    "Date", "Outcome", "Action"
  ], S.unmatched.map(r => [esc(r.contact), when(r.date), esc(r.outcome), button(
    "Match to opportunity", () => simple("match", "Review incoming message", [sel("deal_id",
      "Opportunity", opts(S.deals, "id", "brand"))], ident(r), "Confirm match", r.excerpt))])), button(
    "Capture incoming message", () => simple("capture", "Record an incoming email", [f("provider_id",
      "Unique message ID"), f("address", "Sender email", "email"), sel("outcome", "Response", [
      "positive", "neutral", "declined", "wrong contact", "out of office", "bounce", "opt-out",
      "already paid"
    ]), f("return_date", "Out-of-office return", "date", "", null, false), f("date", "Received on",
      "date", S.clock), f("excerpt", "Approved excerpt", "textarea", "", null, false)])));
  if (page === "Finance" && can("head", "finance")) return card("Collection assistance", table(["Campaign",
    "Instalment", "Previous date", "Revised date", "Evidence"
  ], S.assists.map(a => [esc(S.campaigns.find(c => c.id === a.campaign)?.name), esc(a.instalment_id),
    when(a.previous), when(a.revised), esc(a.evidence)
  ])), can("finance") && S.instalments.length ? button("Record timing change", () => form(
    "Document collection assistance", [sel("instalment_id", "Instalment", S.instalments.map(i => [i
      .id, deal(i.deal_id).brand + " · " + when(i.expected)
    ])), sel("campaign", "Assisting campaign", opts(S.campaigns)), f("previous",
      "Previous expected date", "date"), f("source", "Evidence for change")], "Save assistance",
    async p => {
        const i = S.instalments.find(r => r.id === p.instalment_id);
        await change("attribution", {
          ...p,
          deal_id: i.deal_id,
          revised: i.expected
        })
      }, "The acquisition campaign retains the sponsorship fee.")) : "");
  return ""
}

function financePanels() {
  if (page !== "Finance" || !can("finance", "head")) return "";
  const write = can("finance");
  return card("Pending allocation", table(["Sponsor", "Receipt date", "Pending amount", "Action"], S.intake
      .map(r => [esc(deal(r.deal_id).brand), when(r.date), rupee(r.amount), write ? button("Allocate",
    () => {
        const lines = S.instalments.filter(i => i.deal_id === r.deal_id && i.balance);
        form("Allocate " + rupee(r.amount), lines.map(i => amount(i.id, (i.restricted ? "Restricted" :
          "Festival fee") + " · " + when(i.expected), 0)), "Apply allocations", async p => {
          await change("apply_pending", {
            ...ident(r),
            lines: lines.filter(i => p[i.id] > 0).map(i => ({
              ...ident(i),
              amount: p[i.id]
            }))
          })
        })
      }) : "—"])), write && S.deals.some(d => d.stage === "signed") ? button("Record unapplied receipt",
    () => simple("receive_pending", "Unapplied commercial cash", [sel("deal_id", "Signed sponsor", opts(S
        .deals.filter(d => d.stage === "signed"), "id", "brand")), amount("amount", "Received"), f(
        "date", "Receipt date", "date", S.clock), f("reason", "Reference and reason")])) : "") +
    card("In-kind support", table(["Sponsor", "Support", "Received on", "Valuation"], S.in_kind.map(r => [esc(
        r.brand), esc(r.description), when(r.date), rupee(r.amount)])), write ? button("Log in-kind support",
        () => simple("in_kind", "Record in-kind support", [f("brand", "Sponsor"), f("description",
          "Support delivered"), f("date", "Date", "date", S.clock), amount("amount", "Documented value")])) :
      "") +
    (write ? card("Finance close", empty(S.finance_close.through ? "Ledger postings closed through " + when(S
        .finance_close.through) : "Ledger open for posting."), button("Close period", () => simple(
        "close_period", "Close finance period", [f("through", "Close through", "date", S.clock), f(
          "reason", "Reconciliation evidence")], {
          version: S.finance_close.version
        }, "Close period", "Closing prevents new receipt postings and reversals dated in this period."))) :
      "")
}

function nextActionCell(d) {
  const current = esc(d.next_action || "Set next action") + "<br><small>" + when(d.due) + "</small>";
  if (!can("head","owner")) return current;
  return '<details><summary>' + current + '</summary><form class="inline-edit" data-record="' + esc(d.id) +
    '" data-version="' + esc(d.version) + '">' + field(f("next_action","Next action","text",d.next_action)) +
    field(f("due","Due date","date",d.due)) + '<button type="submit">Save row</button><span class="error" role="alert"></span></form></details>';
}
function wireInlineEdits() {
  for (const el of app.querySelectorAll("form.inline-edit")) {
    el.onsubmit = async event => {
      event.preventDefault();
      const save = el.querySelector("button"); save.disabled = true;
      try {
        await change("deal_edit", {id:el.dataset.record, version:Number(el.dataset.version), ...Object.fromEntries(new FormData(el))});
        notice("Next action saved");
      } catch (error) {
        el.querySelector(".error").textContent = error.message;
      } finally { save.disabled = false; }
    };
  }
}
async function sourceAudit() {
  const m = await api("/api/manifest");
  modal("Workbook import audit", () =>
    '<p class="legend">Source SHA-256</p><code style="overflow-wrap:anywhere">' + esc(m.sha256) + '</code>' +
    table(["Worksheet","Source rows","Unique rows"], Object.entries(m.sheets).map(([name,s]) =>
      [button(name,()=>evidence(name),"btn-link"),esc(s.raw_rows),esc(s.unique_rows)]))+
    '<h3>Import diagnostics</h3>'+table(["Worksheet","Source row","Issue"],m.diagnostics.map(d=>[esc(d.sheet),esc(d.source_row),esc(d.error)]),"No conflicts or missing source references.") +
    '<h3>Snapshot diagnostics</h3>' + (historical.diagnostics.length ? historical.diagnostics.map(d=>'<p>'+esc(JSON.stringify(d))+'</p>').join("") : empty("No ambiguous states at the selected cutoff.")));
}
function workloadPanel() {
  if (page==="Lead register" && S.deals.length) {
    const groups = new Map();
    for (const d of S.deals.filter(d=>!d.archived)) {
      const key=d.org_id || d.brand;const g=groups.get(key)||{brand:d.brand,owner:d.owner,rows:[]};
      g.rows.push(d);groups.set(key,g);
    }
    return card("Organization summary",table(["Organization","Sponsorship lead","Opportunities","Recent touch"],[...groups.values()].map(g=>[
      esc(g.brand),esc(ownerName(g.owner)),esc(g.rows.length),esc(g.rows.map(d=>d.last_touch).filter(Boolean).sort().at(-1)||"No recorded contact")
    ])));
  }
  if (page!=="Campaigns & calendar") return "";
  const end = new Date(Date.parse(S.clock)+7*86400000).toISOString().slice(0,10);
  const work = S.tasks.filter(t=>!["cancelled","done"].includes(t.status)&&t.due>=S.clock&&t.due<end);
  return card("Next seven days of work",table(["Deadline","Owner","Task","Status"],work.sort((a,b)=>a.due.localeCompare(b.due)).map(t=>[
    when(t.due),esc(t.owner),esc(t.title),tag(t.status)
  ])));
}

function agreementEditor(base, draft) {
  const keys = Object.keys(docLabels).filter(k =>
    !["audience","objective"].includes(k) &&
    (draft.restricted || !["prize_recipient","disbursement_route"].includes(k))
  );
  const display = (key, value) => Array.isArray(value) ?
    (key === "schedule" ? JSON.stringify(value, null, 2) : value.join(", ")) : (value || "");
  const fields = keys.map(k => f(k, docLabels[k],
    ["deliverables","reporting","milestones","schedule"].includes(k) ? "textarea" : "text",
    display(k,draft.fields[k]),null,false));
  form("Draft agreement",fields,"Generate draft",async values => {
    await change("document",{...base,deal_version:draft.deal_version,fields:values});
  },"You can save an incomplete draft and complete the outstanding terms before review.");
  const el = content.querySelector("form");
  const grid = el.querySelector(".form-grid");
  const intro = document.createElement("p");
  intro.className="legend";
  intro.textContent="Filled from the records you can access for this opportunity.";
  const ai = document.createElement("button");
  ai.type="button"; ai.textContent="Fill with AI"; ai.disabled=!S.analyst_enabled;
  const status=document.createElement("p");status.className="legend";status.setAttribute("role","status");
  status.textContent=S.analyst_enabled ? "AI can assemble delivery and reporting clauses from linked evidence." :
    "Record autofill is active. Configure MODEL_API_KEY on the server to enable AI clause selection.";
  const heading=document.createElement("h3");
  heading.textContent=draft.needed.length ? "Needs your input" : "Ready for review";
  grid.before(intro,ai,status,heading);
  const review=document.createElement("details");
  const summary=document.createElement("summary");summary.textContent="Review filled fields and optional terms";
  const reviewGrid=document.createElement("div");reviewGrid.className="form-grid";
  review.append(summary,reviewGrid);grid.after(review);
  const edited=new Set();
  const notes={};
  for(const key of keys){
    const input=el.elements.namedItem(key);
    input.addEventListener("input",()=>edited.add(key));
    const label=input.closest("label");
    if(!draft.needed.includes(key))reviewGrid.append(label);
    const note=document.createElement("small");note.className="hint";
    note.textContent=draft.sources[key] || (draft.needed.includes(key)?"Confirm this term before review.":"Optional");
    label.append(note);notes[key]=note;
  }
  ai.onclick=async()=>{
    ai.disabled=true;status.textContent="Checking linked records for applicable clauses…";
    try {
      const result=await api("/api/agreement-fill",{deal_id:base.deal_id,ai:true});
      if (result.deal_version!==draft.deal_version) throw Error("The deal changed. Reopen the draft for current terms.");
      for(const key of ["deliverables","reporting"]){
        if(!edited.has(key)){
          el.elements.namedItem(key).value=display(key,result.fields[key]);
          notes[key].textContent=result.sources[key];
        }
      }
      review.open=true;status.textContent="Review the selected clauses below. Your manual edits have been preserved.";
    } catch(error){status.textContent=error.message}
    finally{ai.disabled=false}
  };
}

let pastSponsors = [], sponsorQuery = "", sponsorFilter = "All sponsors", sponsorOffset = 0;
let directoryRequest = 0;

async function loadSponsorDirectory(day) {
  const request = ++directoryRequest;
  const query = "?date=" + encodeURIComponent(day);
  const [snapshot, directory] = await Promise.all([api("/api/history" + query), api("/api/past-sponsors" + query)]);
  if (request !== directoryRequest) return;
  historical = snapshot;
  pastSponsors = directory.sponsors;
  historyDate = day;
  sponsorOffset = 0;
}

function sponsorWorkbench() {
  const active = b => b.work && b.work.status !== "Removed";
  const due = b => active(b) && b.work.status === "Follow-up planned" && b.work.due <= S.clock;
  const filters = ["All sponsors","Past partners","With deal history","My shortlist","Follow-ups due"];
  const needle = sponsorQuery.trim().toLowerCase();
  const rows = pastSponsors.filter(b => {
    if (sponsorFilter==="My shortlist" && !active(b)) return false;
    if (sponsorFilter==="Follow-ups due" && !due(b)) return false;
    if (sponsorFilter==="With deal history" && !b.deals.length) return false;
    if (sponsorFilter==="Past partners" && !b.deals.some(d=>d.stage==="partner_confirmed")) return false;
    return !needle || [b.name,b.sector,...b.contacts.flatMap(c=>[c.name,c.title]),
      ...b.deals.flatMap(d=>[d.name,d.id,d.stage,d.campaign])].some(v=>String(v||"").toLowerCase().includes(needle));
  }).sort((a,b)=> Number(due(b))-Number(due(a)) || (sponsorFilter==="My shortlist"?
      (a.work.due||"9999").localeCompare(b.work.due||"9999"):0) || b.deals.length-a.deals.length || a.name.localeCompare(b.name));
  const controls='<div class="filters"><label class="wide">Find a sponsor, contact or deal<input id="past-query" type="search" placeholder="Search name, sector, role or campaign" value="'+esc(sponsorQuery)+'"></label>'+
    '<label>Show<select id="past-filter">'+filters.map(k=>'<option '+(k===sponsorFilter?"selected":"")+'>'+esc(k)+'</option>').join("")+'</select></label></div>';
  return card("Sponsor directory",'<p class="legend">CampusFest 2025 · synthetic contacts and deal records through '+when(historyDate)+'. Open a sponsor to review its history or plan your next action.</p>'+
    controls+'<p class="legend">'+rows.length+' matching sponsors · '+pastSponsors.filter(active).length+' on your list · '+pastSponsors.filter(due).length+' follow-ups due</p>'+
    table(["Sponsor","Contacts","Past deals","Your next action"],rows.slice(sponsorOffset,sponsorOffset+12).map(b=>[
      button(b.name,()=>sponsorProfile(b),"btn-link")+"<br><small>"+esc(b.sector)+"</small>",
      esc(b.contacts[0]?.name||"No recorded contact")+(b.contacts.length>1?"<br><small>+"+(b.contacts.length-1)+" more</small>":""),
      b.deals.length?b.deals.map(d=>tag((d.stage||"Stage unavailable").replaceAll("_"," "))).join(" "):"—",
      active(b)?button(b.work.status,()=>editSponsorWork(b))+"<br><small>"+esc(b.work.note)+(b.work.due?" · "+when(b.work.due):"")+"</small>":button("Shortlist",()=>saveSponsorWork(b,{status:"Shortlisted",note:"",due:""}))
    ]),"No matching sponsors. Try another search or view.")+
    '<div class="controls">'+(sponsorOffset?button("Previous sponsors",()=>{sponsorOffset-=12;render()}):"")+
    (sponsorOffset+12<rows.length?button("More sponsors",()=>{sponsorOffset+=12;render()}):"")+'</div>');
}

function wireSponsorSearch() {
  const input=app.querySelector("#past-query"), select=app.querySelector("#past-filter");
  if(!input) return;
  input.oninput=()=>{
    sponsorQuery=input.value;sponsorOffset=0;
    const position=input.selectionStart;render();
    const next=app.querySelector("#past-query");next.focus();next.setSelectionRange(position,position);
  };
  select.onchange=()=>{sponsorFilter=select.value;sponsorOffset=0;render();app.querySelector("#past-filter").focus()};
}

async function saveSponsorWork(b, fields) {
  await change("past_sponsor_work",{...fields,brand_id:b.id,version:b.work?.version});
  await loadSponsorDirectory(historyDate);render();
  notice(fields.status==="Removed"?"Removed from your list":"Sponsor follow-up saved");
}
function editSponsorWork(b) {
  form("Follow up with "+b.name,[
    sel("status","Work status",["Shortlisted","Follow-up planned","Reviewed","Removed"],b.work?.status||"Follow-up planned"),
    f("note","Next action or review note","textarea",b.work?.note||"",null,false),
    f("due","Follow-up date","date",b.work?.due||"",null,false)
  ],"Save follow-up",async values=>{await saveSponsorWork(b,values)},
  "Planned follow-ups need a date and a next action. Your list is private to this workspace and role.");
}
function sponsorProfile(b) {
  const moneyINR=n=>n==null?"Unavailable":rupee(n*100);
  modal(b.name,()=>'<p class="legend">'+esc(b.sector)+' · CampusFest 2025 · '+esc(b.id)+'</p><div class="controls">'+
    button("Plan follow-up",()=>editSponsorWork(b),"primary")+
    (S.demo&&can("head","owner")?button("Start new opportunity",()=>dealForm({brand:b.name,sector:b.sector,amount:0,
      source:"CampusFest 2025 · "+b.id,contact:b.contacts[0]?.name||"",next_action:b.work?.note||"",due:b.work?.due||S.clock})):"")+
    '</div>'+card("Sponsor contacts",table(["Name","Role","Contact ID"],b.contacts.map(c=>[esc(c.name),esc(c.title),esc(c.id)])))+
    card("Past deals",b.deals.length?b.deals.map(d=>'<section><h3>'+esc(d.name)+'</h3><p>'+esc(d.id)+' · '+esc(d.support)+' · '+esc(d.campaign)+'</p>'+
      table(["Last recorded stage","Proposed value","Confirmed value"],[[tag((d.stage||"Unavailable").replaceAll("_"," ")),moneyINR(d.proposed),moneyINR(d.confirmed)]])+
      '<details><summary>Stage history</summary>'+table(["Effective date","Stage","Source ID"],d.timeline.map(t=>[when(t.date),esc(t.stage),esc(t.id)]))+'</details></section>').join(""):empty("No opportunity recorded by this date."))+
    card("Contact history",table(["Date","Contact","Channel","Interaction","Outcome"],b.touches.slice().reverse().map(t=>[when(t.date),esc(t.contact),esc(t.channel),esc(t.event),esc(t.outcome)])))+
    (b.work&&b.work.status!=="Removed"?card("Your follow-up",'<p>'+esc(b.work.note||b.work.status)+'</p><p>'+when(b.work.due)+'</p>'):""));
}

function deckGuide(base) {
  const d = deal(base.deal_id);
  const right = slot(d.slot);
  const csr = base.kind === "csr";
  const projects = S.projects.filter(p => p.category === "CSR").map(p => [p.id,p.name]);
  // Account owners can select the two scenario projects when financial project records are scoped out.
  if (!projects.length) projects.push(["1","Women-founder expo access"],["2","Cleanliness pilot"]);
  const schedule = S.instalments.filter(i => i.deal_id === d.id);
  const fields = {};
  const questions = [];
  function ask(key, prompt, choices, optional = false) {
    questions.push({key, prompt, choices, optional});
  }
  if (csr) ask("project_id","Which project is this deck for?",projects);
  ask("audience","Who do you want this proposal to reach?",csr
    ? ["Women founders and early-stage entrepreneurs","Student volunteers and community partners","The project’s participating community"]
    : ["Student founders","Startup teams and investors","Festival attendees"]);
  ask("objective","What should this partnership achieve?",csr
    ? ["Expand access to entrepreneurship opportunities","Support an event cleanliness pilot","Document the project’s community outcomes"]
    : ["Introduce the sponsor to founders","Build awareness among festival attendees","Start conversations with potential partners"]);
  ask("deliverables","What should the sponsor receive?",csr
    ? ["A project delivery plan and an outcome report","An activity summary and evidence of delivery"]
    : [right.rights,"A scoped activation plan for "+right.scope]);
  if (!csr && schedule.length) {
    fields.milestones = schedule.map(i => rupee(i.amount)+" · "+when(i.expected)+(i.restricted?" · restricted prize":" · event fee")).join("\n");
  }
  ask("milestones","How should the proposed payments be structured?",[
    ...(fields.milestones ? [fields.milestones] : []),
    "Proposed: one payment after agreement execution, with the date to be agreed.",
    "Proposed: an advance and a balance payment, with amounts and dates to be agreed."
  ]);
  if (!csr && right.restricted_paise) {
    ask("prize_recipient","Who is the intended prize recipient?",["The selected winner of "+right.scope]);
    ask("disbursement_route","Which prize payment route should the proposal describe?",[
      "Proposed direct payment from sponsor to the verified winner, subject to agreement.",
      "Proposed transfer through the organizer’s restricted prize allocation, subject to agreement."
    ]);
  }
  ask("reporting","How should outcomes be reported?",["A post-event delivery summary","An activity log and aggregate results"],true);
  ask("permitted_marks","What branding permission should the draft request?",["Written approval before using either party’s marks","Text-only recognition"],true);

  const guided = questions.filter(q => !q.optional && !Object.hasOwn(fields,q.key));
  let index = 0, editing = null, custom = false;
  function choose(q,value) {
    fields[q.key] = value;
    if (editing) editing = null; else index++;
    custom = false;
    show();
  }
  function optionLabel(q,value) {
    if (q.key === "project_id") return projects.find(p => p[0] === value)?.[1] || "";
    return value;
  }
  async function generate() {
    const result = await change("document",{deal_id:d.id, deal_version:d.version, kind:"deck",
      fields:csr ? {...fields,category:"csr"} : {...fields}});
    const document = S.documents.find(doc => doc.id === result.id);
    if (document) docView(document);
    else dialog.close();
    notice("Deck generated");
  }
  function show() {
    const q = editing || guided[index];
    modal("Deck assistant", () => {
      const context = '<p class="legend">'+esc(d.brand)+' · '+esc(csr?"CSR project deck":right.package)+'</p>';
      if (!q) {
        return context+'<h3 tabindex="-1" class="guide-title">Review your deck</h3>'+
          '<p class="legend">Check your answers before creating a new draft version.</p>'+
          table(["Field","Draft answer",""],questions.map(item=>[
            esc(docLabels[item.key] || "CSR project"),
            esc(optionLabel(item,fields[item.key]) || (item.optional?"Optional":"To confirm")),
            button("Edit "+(docLabels[item.key] || "project"),()=>{editing=item;custom=false;show()},"btn-link")
          ]))+'<div class="controls">'+button("Generate deck",generate,"primary")+'</div>';
      }
      const answers = q.choices.map(choice => {
        const [value,label] = Array.isArray(choice)?choice:[choice,choice];
        return button(label,()=>choose(q,value),value===fields[q.key]?"primary":"");
      }).join("");
      return context+'<p class="legend">'+(editing?"Edit answer":"Question "+(index+1)+" of "+guided.length)+'</p>'+
        '<h3 tabindex="-1" class="guide-title">'+esc(q.prompt)+'</h3><div class="guide-choices">'+answers+'</div>'+
        (q.key!=="project_id"?(custom?
          '<form class="guide-custom"><label class="field">Your answer<textarea required maxlength="2000">'+esc(fields[q.key]||"")+'</textarea></label><button class="primary">Use this answer</button></form>'
          :button("Write my own answer",()=>{custom=true;show()},"btn-link")):"")+
        '<div class="controls">'+(editing?button("Return to review",()=>{editing=null;custom=false;show()}):
          (index?button("Back",()=>{index--;custom=false;show()}):""))+
        (q.key!=="project_id"?button("Leave for later",()=>choose(q,"")):"")+'</div>';
    });
    const form = content.querySelector(".guide-custom");
    if (form) {
      const input=form.querySelector("textarea");input.focus();
      form.onsubmit=e=>{e.preventDefault();if(input.value.trim())choose(q,input.value.trim())};
    } else content.querySelector(".guide-title")?.focus();
  }
  show();
}

function uiIcon(name) {
  const shapes = {
    menu:'M4 6h16M4 12h16M4 18h16',
    Overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
    "Lead register":'M3 5h5v14H3z M10 5h5v10h-5z M17 5h4v6h-4z',
    Finance:'M3 7h18v13H3z M3 7l15-4v4 M16 12h5v4h-5z',
    "Campaigns & calendar":'M3 5h18v16H3z M7 3v5 M17 3v5 M3 10h18 M7 14h3 M13 14h3',
    "Inbox & tasks":'M3 5h18v14H3z M3 6l9 7 9-7',
    Documents:'M6 3h9l4 4v14H6z M15 3v5h4 M9 12h7 M9 16h5',
    "Historical data":'M3 4h18v4H3z M5 8v12h14V8 M10 12h4',
    Administration:'M4 7h16 M4 17h16 M9 4v6 M15 14v6',
    chat:'M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1h-9l-6 4v-4H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z M7 9h10 M7 12h6',
    close:'M6 6l12 12 M18 6L6 18',send:'M12 19V5 M6 11l6-6 6 6'
  };
  return '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="'+shapes[name]+'"/></svg>';
}

function workspaceNavigation(){
  const groups = [
    ["Daily work",["Overview","Lead register","Inbox & tasks"]],
    ["Sponsorship",["Campaigns & calendar","Historical data","Documents","Finance"]],
    ["Settings",["Administration"]]
  ];
  return groups.map(([label,items])=>{
    const visible=items.filter(n=>nav().includes(n));
    if(!visible.length)return "";
    return '<div class="nav-group"><small>'+label+'</small>'+visible.map(n=>
      '<a href="#'+encodeURIComponent(n)+'" data-page="'+esc(n)+'" '+(page===n?'aria-current="page" class="active"':'')+'>'+uiIcon(n)+'<span>'+esc(pageTitle(n))+'</span></a>').join("")+'</div>';
  }).join("");
}
function wireWorkspaceMenu(){
  const menu=document.querySelector("#menu-toggle"), side=document.querySelector(".side");
  const scrim=document.createElement("button");scrim.className="menu-scrim";scrim.setAttribute("aria-label","Close menu");scrim.hidden=true;
  side.after(scrim);
  function toggle(open){
    side.classList.toggle("open",open);menu.setAttribute("aria-expanded",String(open));scrim.hidden=!open;
    if(open)side.querySelector('[aria-current="page"]')?.focus();else menu.focus();
  }
  menu.onclick=()=>toggle(!side.classList.contains("open"));scrim.onclick=()=>toggle(false);
  side.onkeydown=e=>{if(e.key==="Escape")toggle(false)};
}

const activeSections = {};
function organizeSections(){
  const groups={
    "Lead register":[["Pipeline",["Opportunity register","Saved views","Closed opportunities"]],["Contacts",["Organization contacts","Billing contacts","Organization summary"]],["Inventory",["Package inventory","Inventory operations"]]],
    Finance:[["Collections",["Instalments","Receipt ledger","Pending allocation","Collection assistance"]],["Budget & costs",["Expenses and commitments","Finance controls","Finance close"]],["Other funding",["Projects and direct grants","In-kind support"]]],
    "Campaigns & calendar":[["Campaigns",[]],["Calendar",["Festival checkpoints","Calendar exceptions","Working calendars","Next seven days of work"]]],
    "Inbox & tasks":[["Tasks",["Team tasks","Task export","Task budget grants","Sponsor deliverables"]],["Correspondence",["Manual inbox","Outbound review","Incoming message matching"]]],
    "Historical data":[["Find sponsors",["Sponsor directory"]],["Benchmark & sources",["CampusFest 2025 benchmark","Campaign evidence","Stage conversion"]]]
  }[page];
  if(!groups)return;
  const main=document.querySelector("#main"), panels=Array.from(main.children).filter(el=>!el.classList.contains("page-head"));
  for(const el of panels){
    const title=el.querySelector("h2")?.textContent;
    el.dataset.section=(groups.find(([,titles])=>titles.includes(title))||groups[0])[0];
  }
  const available=groups.filter(([label])=>panels.some(el=>el.dataset.section===label));
  if(available.length<2)return;
  const strip=document.createElement("div");strip.className="section-switch";strip.setAttribute("role","group");strip.setAttribute("aria-label","Page sections");
  const choose=label=>{
    activeSections[page]=label;
    panels.forEach(el=>el.hidden=el.dataset.section!==label);
    [...strip.children].forEach(b=>b.setAttribute("aria-pressed",String(b.textContent===label)));
  };
  for(const [label] of available){const b=document.createElement("button");b.type="button";b.textContent=label;b.onclick=()=>choose(label);strip.append(b)}
  main.querySelector(".page-head").after(strip);
  choose(available.some(([label])=>label===activeSections[page])?activeSections[page]:available[0][0]);
}

let agentOpen=false, agentBusy=false, agentDraft="", agentEpoch=0, agentError="";
function clearAgent(){
  agentEpoch++;agentOpen=false;agentBusy=false;agentDraft="";agentError="";
  conversation=[];
  document.querySelector("#agent-dock").replaceChildren();
}
async function sendToAgent(question){
  const q=question.trim();if(!q||agentBusy)return;
  const epoch=agentEpoch;
  agentBusy=true;agentError="";agentDraft="";conversation.push({q});
  syncAgent();
  try {
    const prior_questions=conversation.slice(0,-1).filter(m=>m.q).slice(-2).map(m=>m.q);
    const reply=await api("/api/action",{action:"ask",op:actionID(),question:q,prior_questions});
    if(epoch===agentEpoch)conversation.push(reply);
  } catch(err){
    if(epoch===agentEpoch){conversation.pop();agentDraft=q;agentError=err.message}
  } finally {
    if(epoch===agentEpoch){agentBusy=false;syncAgent();if(agentOpen)document.querySelector("#agent-input")?.focus()}
  }
}
function formatAgentAnswer(value) {
  const inline = text => text.split(/(`[^`\n]+`)/g).map(part => {
    if (part.startsWith("`") && part.endsWith("`")) return "<code>"+esc(part.slice(1,-1))+"</code>";
    // Providers may escape each star or wrap an already-bold phrase a second time.
    const normalized = part.replace(/\\+(?=\*)/g, "").replace(/\*{4,}/g,"**");
    return esc(normalized).replace(/\*\*\s*([^*]+?)\s*\*\*/g,"<strong>$1</strong>")
      .replace(/__([^_]+)__/g,"<strong>$1</strong>").replace(/\*\*/g,"")
  }).join("");
  const blocks = [];
  let items = [], list = "", paragraph = [], start = 1;
  function flush() {
    if (paragraph.length) blocks.push("<p>"+inline(paragraph.join("\n")).replaceAll("\n","<br>")+"</p>");
    if (items.length) blocks.push("<"+list+(list==="ol" && start!==1?' start="'+start+'"':'')+">"+items.map(s=>"<li>"+inline(s)+"</li>").join("")+"</"+list+">");
    paragraph=[]; items=[]; list=""
  }
  for (const line of String(value??"").split(/\r?\n/)) {
    const bullet = /^\s*([-*•]|\d+[.)])\s+(.+)$/.exec(line);
    if (!line.trim()) { flush(); continue }
    if (bullet) {
      const type = /^\d/.test(bullet[1])?"ol":"ul";
      if (paragraph.length || (list && list!==type)) flush();
      if (!items.length && type==="ol") start=parseInt(bullet[1],10);
      list=type;items.push(bullet[2])
    } else {
      if (items.length) flush();
      paragraph.push(line)
    }
  }
  flush();
  return blocks.join("")
}
function syncAgent(){
  const dock=document.querySelector("#agent-dock");
  if(!S||can("guest")){dock.replaceChildren();return}
  const suggestions=can("head","owner","finance")?[
    ["Count open deals","How many deals are going on as of now?"],
    ["Explain campaign performance","Which campaigns deserve more effort and what evidence supports that decision?"],
    ["Find payment risks","Which payments are at risk?"],
    ["Investigate bottlenecks","Where is our sponsorship pipeline getting stuck and what should we try first?"]
  ]:can("volunteer")?[["My assigned tasks","What tasks are assigned to me?"]]:[];
  const messages=conversation.map((m,i)=>m.q?'<div class="agent-question">'+esc(m.q)+'</div>':
    '<article class="agent-answer">'+(m.cash_checkpoints||[]).map(c=>'<p><strong>'+
      esc(c.signed_schedule_cash_forecast??c.net_cash_received)+'</strong> · '+
      (c.signed_schedule_cash_forecast==null?'Received by ':'Forecast through ')+when(c.through_date_inclusive_IST)+
      (c.signed_schedule_cash_forecast==null?'':'<br><small>'+esc(c.net_cash_received)+' received + '+esc(c.still_expected_by_cutoff)+' scheduled</small>')+'</p>').join("")+
    '<div class="agent-prose">'+formatAgentAnswer(m.answer)+'</div>'+
    (m.as_of?'<small>'+esc(m.scenario)+' · '+when(m.as_of)+'</small>':"")+
    (m.evidence?.length?'<details><summary>View sources ('+m.evidence.length+')</summary><div class="agent-sources">'+m.evidence.map((r,j)=>'<button data-evidence="'+i+','+j+'">'+(j+1)+'. '+esc(r.label)+'</button>').join("")+'</div></details>':"")+
    (m.preview?'<div class="actions"><button data-confirm="'+i+'">Confirm task</button><button data-cancel="'+i+'">Cancel</button></div>':"")+'</article>').join("");
  dock.innerHTML=(agentOpen?'<section id="agent-panel" role="dialog" aria-modal="false" aria-labelledby="agent-heading"><header><div class="agent-mark">'+uiIcon("chat")+'</div><div><h2 id="agent-heading">AI Analyst Agent</h2><small>'+esc(S.demo?"Reviewer sandbox":"Live workspace")+' · '+esc(roles[S.role])+'</small></div><button type="button" data-hide aria-label="Minimize AI Analyst Agent">'+uiIcon("close")+'</button></header>'+
    '<div class="agent-stream" role="log" aria-live="polite">'+(!conversation.length?'<h3>What would you like to investigate?</h3><p>Ask about records available to your role.</p><div class="agent-prompts">'+suggestions.map(([label],i)=>'<button data-prompt="'+i+'">'+esc(label)+'</button>').join("")+'</div>':messages)+
    (agentBusy?'<p class="agent-status">Checking workspace records…</p>':"")+(agentError?'<p class="error" role="alert">'+esc(agentError)+'</p>':"")+'</div>'+
    '<form id="agent-form"><label class="sr" for="agent-input">Message the analyst</label><textarea rows="2" maxlength="1200" id="agent-input" placeholder="Ask about your workspace…" required>'+esc(agentDraft)+'</textarea><button class="agent-send" aria-label="Send message" '+(agentBusy?"disabled":"")+'>'+uiIcon("send")+'</button></form></section>':"")+
    '<button type="button" id="agent-launch" aria-label="'+(agentOpen?"Minimize":"Open")+' AI Analyst Agent" aria-expanded="'+agentOpen+'" aria-controls="agent-panel" title="AI Analyst Agent">'+uiIcon(agentOpen?"close":"chat")+'</button>';
  const toggle=open=>{
    agentOpen=open;syncAgent();
    dock.querySelector(open?"#agent-input":"#agent-launch").focus();
  };
  dock.querySelector("#agent-launch").onclick=()=>toggle(!agentOpen);
  if(!agentOpen)return;
  dock.querySelector("[data-hide]").onclick=()=>toggle(false);
  const input=dock.querySelector("#agent-input"), form=dock.querySelector("form");
  input.oninput=()=>agentDraft=input.value;
  input.onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();form.requestSubmit()}};
  dock.querySelector("#agent-panel").onkeydown=e=>{if(e.key==="Escape"){e.preventDefault();toggle(false)}};
  form.onsubmit=e=>{e.preventDefault();sendToAgent(input.value)};
  for(const b of dock.querySelectorAll("[data-prompt]"))b.onclick=()=>sendToAgent(suggestions[Number(b.dataset.prompt)][1]);
  for(const b of dock.querySelectorAll("[data-evidence]"))b.onclick=async()=>{
    const [i,j]=b.dataset.evidence.split(",").map(Number),r=conversation[i].evidence[j];
    try{if(r.kind==="history")await evidence(r.sheet,r.record_id);else showEvidence(r)}catch(err){notice(err.message)}
  };
  for(const b of dock.querySelectorAll("[data-confirm],[data-cancel]"))b.onclick=async()=>{
    if(agentBusy)return;
    const epoch=agentEpoch,cancel=b.hasAttribute("data-cancel"),m=conversation[Number(cancel?b.dataset.cancel:b.dataset.confirm)];
    agentBusy=true;agentError="";syncAgent();
    try{const reply=await change("confirm",{token:m.preview.token,cancel});if(epoch===agentEpoch){delete m.preview;conversation.push(reply)}}
    catch(err){if(epoch===agentEpoch)agentError=err.message}
    finally{if(epoch===agentEpoch){agentBusy=false;syncAgent()}}
  };
  const stream=dock.querySelector(".agent-stream");stream.scrollTop=stream.scrollHeight;
}
