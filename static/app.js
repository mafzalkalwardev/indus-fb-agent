"use strict";
const $ = (s) => document.querySelector(s),
  all = (s) => [...document.querySelectorAll(s)];
const paths = {
  Overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  Leads:
    "M15 21v-2a6 6 0 0 0-12 0v2 M9 3a4 4 0 1 0 .1 0 M16 4q7 4 0 8 M17 15q5 1 4 6",
  Approvals: "M8 3h8v4H8z M7 5H4v16h16V5h-3 M8 14l3 3 5-6",
  Groups: "M3 6l9-4 9 4-9 5z M3 12l9 5 9-5 M3 17l9 5 9-5",
  Activity: "M2 12h5l3-9 4 18 3-9h5",
  Settings:
    "M3 6h6m4 0h8 M3 12h12m4 0h2 M3 18h3m4 0h11 M9 4h4v4H9z M15 10h4v4h-4z M6 16h4v4H6z",
  Evaluation: "M4 20V9m6 11V5m6 15v-7m5 7H2",
  Phase: "M5 22V3m0 1q4-3 8 0t8 0v10q-4 3-8 0t-8 0",
  moon: "M19 17A10 10 0 0 1 8 4a9 9 0 1 0 11 13Z",
  lock: "M5 10h14v11H5z M8 10V6a4 4 0 1 1 8 0v4",
  visit: "M2 12Q12-4 22 12Q12 28 2 12 M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0",
  comment: "M4 5h16v12H9l-5 4z M8 10h8 M8 13h4",
  post: "M4 4h16v16H4z M8 8h8m-8 4h8m-8 4h4",
  join: "M13 20q-5-10-11 0 M8 4a4 4 0 1 0 .1 0 M18 9v8m-4-4h8",
  tokens: "M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10",
};
const icon = (k, n = 18) =>
  '<svg width="' +
  n +
  '" height="' +
  n +
  '" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.65" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="' +
  paths[k] +
  '"/></svg>';
const pages = Object.keys(paths).slice(0, 8),
  statuses = ["new", "replied", "in_conversation", "signed", "lost", "spam"],
  categories = [
    "driver_needs_load",
    "truck_available",
    "broker_posting_load",
    "dispatcher_promo",
    "question_other",
    "irrelevant",
  ];
const esc = (v) =>
  String(v ?? "—").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
let token = sessionStorage.getItem("indus") || "",
  csrf = "",
  page = "Overview",
  o,
  d,
  tab = "",
  timer,
  dirty = false,
  latest = 0;
const fmt = (t) =>
  t
    ? new Date(t * 1000).toLocaleString("en-US", {
        timeZone: o.limits.timezone,
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      })
    : "—";
function dateKey(t) {
  return new Date(t * 1000).toLocaleDateString("sv-SE", {
    timeZone: o.limits.timezone,
  });
}
const pill = (x) => '<span class="pill">' + esc(x) + "</span>";
const btn = (a, title, id = "", cls = "", extra = "") =>
  '<button class="' +
  cls +
  '" data-act="' +
  a +
  '" data-id="' +
  esc(id) +
  '" ' +
  extra +
  ">" +
  title +
  "</button>";
const opts = (arr, val) =>
  arr
    .map(
      (x) =>
        "<option " +
        (x === val ? "selected" : "") +
        ' value="' +
        esc(x) +
        '">' +
        esc(x) +
        "</option>",
    )
    .join("");
function sel(id, arr, val, empty) {
  return (
    '<select id="' +
    id +
    '" aria-label="' +
    esc(empty || id) +
    '">' +
    (empty ? '<option value="">' + esc(empty) + "</option>" : "") +
    opts(arr, val) +
    "</select>"
  );
}
const panel = (title, content, right = "") =>
  '<section class="panel"><div class="between"><h2>' +
  title +
  "</h2>" +
  right +
  "</div>" +
  content +
  "</section>";
const empty = (title, info = "") =>
  '<div class="empty"><h2>' + title + "</h2>" + info + "</div>";
const table = (headers, rows) =>
  rows.length
    ? '<div class="scroll"><table><thead><tr>' +
      headers
        .split("|")
        .map((h) => "<th>" + h + "</th>")
        .join("") +
      "</tr></thead><tbody>" +
      rows.join("") +
      "</tbody></table></div>"
    : empty("No matching records");
const row = (cells, a = "", id = "") =>
  "<tr " +
  (a ? 'data-act="' + a + '" data-id="' + esc(id) + '"' : "") +
  ">" +
  cells.map((c) => "<td>" + c + "</td>").join("") +
  "</tr>";
function modal(title, s) {
  $("#caption").textContent = title;
  $("#detail").innerHTML = s;
  $("dialog").showModal();
}
function toast(msg) {
  $("#toast").textContent = msg;
  $("#toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").hidden = true), 4200);
}
function theme() {
  document.documentElement.classList.toggle(
    "dark",
    localStorage.theme === "dark",
  );
}
theme();
$("#theme").innerHTML = icon("moon");
$("#lock").innerHTML = icon("lock");
$("#theme").onclick = () => {
  localStorage.theme = localStorage.theme === "dark" ? "light" : "dark";
  theme();
};
$("#lock").onclick = () => {
  sessionStorage.clear();
  location.reload();
};
$("#menu").onclick = () => $("aside").classList.toggle("open");
$("#close").onclick = () => $("dialog").close();
all(".brand").forEach(
  (el) =>
    (el.innerHTML =
      '<svg width="35" height="35" viewBox="0 0 40 40"><path fill="currentColor" d="M0 33L12 6h8L8 33zm12 0L24 6h8L20 33zm12 0 9-20 5 11-5 9z"/></svg><div>INDUS<em>TRANSPORT LLC</em></div>'),
);
$("#unlock").onclick = () => {
  token = $("#key").value.trim();
  $("#key").value = "";
  refresh(true);
};
$("#key").onkeydown = (e) => {
  if (e.key === "Enter") $("#unlock").click();
};
const headers = () => ({
  Authorization: "Bearer " + token,
  "X-CSRF": csrf,
  "Content-Type": "application/json",
});
async function refresh(force = false) {
  if (!token) return;
  let seq = ++latest;
  try {
    const r = await fetch("/api/" + page.toLowerCase(), { headers: headers() });
    if (r.status === 401) {
      sessionStorage.clear();
      token = "";
      $("#shell").hidden = true;
      $("#entry").hidden = false;
      $("#err").textContent = "Check the access key.";
      return;
    }
    if (!r.ok) throw Error();
    const j = await r.json();
    if (seq !== latest) return;
    sessionStorage.setItem("indus", token);
    csrf = j.csrf;
    o = j.overview;
    $("#entry").hidden = true;
    $("#shell").hidden = false;
    $("#mode").textContent = o.demo ? "DEMO" : "LOCAL";
    $("#live").innerHTML =
      '<i class="dot"></i> Updated ' + new Date().toLocaleTimeString();
    $("#title").textContent = page;
    $("nav").innerHTML = pages
      .map(
        (name, i) =>
          (i === 5 ? "<small>MANAGEMENT</small>" : "") +
          btn(
            "page",
            icon(name) +
              name +
              (i === 2 && o.queue ? "<i>" + o.queue + "</i>" : ""),
            name,
            name === page ? "active" : "",
          ),
      )
      .join("");
    $("#asidefoot").innerHTML =
      "<b>Phase " +
      o.phase +
      " · " +
      [
        "Setup",
        "Read-only monitor",
        "Draft replies",
        "Posts & joins",
        "Limited autonomy",
      ][o.phase] +
      "</b>" +
      esc(o.limits.timezone) +
      "<br>Local dashboard • 5s refresh";
    const hard = o.state === "HARD-STOPPED";
    $("#warning").innerHTML = hard
      ? "HARD-STOPPED &nbsp; " +
        esc(o.reason) +
        " &nbsp; " +
        btn("resume", "Review and resume")
      : "";
    $("#warning").hidden = !hard;
    if (
      !force &&
      (dirty ||
        $("dialog").open ||
        ($("#body").contains(document.activeElement) &&
          document.activeElement.matches("select,input,textarea")))
    )
      return;
    const duration = $("#duration")?.value;
    const filters = {};
    all("[data-filter] input,[data-filter] select").forEach(
      (el) => (filters[el.id] = el.value),
    );
    const scroll = $(".scroll")?.scrollLeft || 0;
    d = j.data;
    $("#body").innerHTML = render();
    if (duration && $("#duration")) $("#duration").value = duration;
    countdown();
    Object.entries(filters).forEach(([id, v]) => {
      if ($("#" + id)) $("#" + id).value = v;
    });
    filter();
    if ($(".scroll")) $(".scroll").scrollLeft = scroll;
  } catch {
    $("#live").textContent = "Disconnected";
    $("#err").textContent = "Could not connect. Check the local server.";
    $("#warning").hidden = false;
    $("#warning").textContent = "Dashboard disconnected. Status may be stale.";
  }
}
async function act(op, values = {}) {
  try {
    const r = await fetch("/action", {
      method: "POST",
      headers: headers(),
      body: JSON.stringify({ op, ...values }),
    });
    const x = await r.json();
    if (!r.ok) {
      alert(x.message);
      if (!dirty) await refresh(true);
      return;
    }
    $("dialog").close();
    dirty = false;
    toast(x.message);
    await refresh(true);
  } catch {
    toast("Action unconfirmed. Check the dashboard before retrying.");
  }
}
const art =
  '<svg class="art" viewBox="0 0 480 210" preserveAspectRatio="xMaxYMid slice"><g fill="none" stroke="#92dbca" opacity=".14">' +
  Array.from(
    { length: 22 },
    (_, i) =>
      '<path transform="translate(' +
      i * 7 +
      " " +
      i * 7 +
      ')" d="M30 -140 Q-20 35 110 20 T260 86 T480 140"/>',
  ).join("") +
  '</g><path d="M72 174C112 111 145 157 192 103S275 60 306 86 401 89 414 33" fill="none" stroke="#99e5ce" stroke-dasharray="6 6" stroke-width="2"/><g fill="#ffb55e" stroke="#123d45" stroke-width="5"><circle cx="72" cy="174" r="7"/><circle cx="414" cy="33" r="8"/></g><g transform="translate(238 105)"><path fill="#f3f6f1" d="M0 0h122v52H0z"/><path fill="#c8d9d6" d="M0 47h122v5H0z"/><path fill="#ffb25e" d="M126 10h25l19 23v19h-44z"/><path fill="#19484a" d="M135 16h13l12 15h-25z"/><path stroke="#0a2938" stroke-width="5" d="M0 54h172"/><path fill="#eb9851" d="M37 38l12-26h8L45 38zm13 0 12-26h8L58 38zm13 0 9-19 4 10-4 9z"/>' +
  [18, 39, 112, 153]
    .map(
      (x) =>
        '<circle cx="' +
        x +
        '" cy="55" r="9" stroke="#092735" stroke-width="6" fill="#bbd0cf"/>',
    )
    .join("") +
  "</g></svg>";
function home() {
  const l = o.limits;
  return (
    '<section class="hero ' +
    (o.state === "RUNNING" || (o.monitor && !o.reason && o.state !== "PAUSED") ? "" : "off") +
    '">' +
    art +
    '<small>AGENT STATUS</small><h1><i class="dot"></i>' +
    (o.monitor && !o.reason && o.state !== "PAUSED" ? "MONITORING" : o.state) +
    " " +
    pill("Phase " + o.phase) +
    '</h1><div class="line"><span>' +
    String(l.start).padStart(2, "0") +
    ":00 – " +
    l.end +
    ":00 · " +
    (o.active ? "Active hours" : "Outside hours") +
    "</span><span>Last cycle &nbsp; " +
    fmt(o.cycle) +
    "</span><span>Next eligible visit &nbsp; " +
    fmt(o.next) +
    '</span></div><div class="tools">' +
    (o.monitor ? "<span>" + esc(o.monitor) + " / " + esc(o.monitorName || "#" + o.monitorGroup) + "</span>" :
      o.state === "READY" ? "<span>Idle. Start monitoring in Groups.</span>" : "") +
    btn("stop", "■ &nbsp; Stop", "", "danger") +
    sel("duration", ["1 hour", "4 hours", "Until tomorrow"]) +
    btn("pause", "Ⅱ &nbsp; Pause") +
    btn("resume", "▷ &nbsp; Resume", "", "primary") +
    "</div>" +
    (o.state === "PAUSED" ? "<br>Paused until " + fmt(o.pause) : "") +
    "</section>" +
    panel(
      "Usage & limits",
      '<div class="usage">' +
        Object.entries(o.usage)
          .map(
            ([k, [a, b]], i) =>
              '<div class="meter"><div class="line">' +
              icon(k, 16) +
              {
                visit: "Feed visits",
                comment: "Replies sent",
                post: "Group posts",
                join: "Join requests",
                tokens: "Monthly tokens",
              }[k] +
              '</div><div class="value"><strong>' +
              a.toLocaleString() +
              "</strong> / " +
              b.toLocaleString() +
              '</div><progress max="' +
              b +
              '" value="' +
              a +
              '"></progress></div>',
          )
          .join("") +
        "</div>",
      '<span class="meta">Today · ' +
        l.refresh_minutes +
        " min minimum refresh</span>",
    ) +
    '<div class="cols">' +
    panel(
      "Last 24 hours",
      '<div class="metrics">' +
        Object.entries(o.last)
          .map(([k, v]) => "<div><strong>" + v + "</strong>" + k + "</div>")
          .join("") +
        "</div>",
      btn("page", "View leads →", "Leads"),
    ) +
    panel(
      "System health",
      '<div class="health">' +
        Object.entries(o.health)
          .map(
            ([k, v]) =>
              '<div class="between"><span>' +
              (v && !o.issues?.[k] ? '<i class="dot"></i>' : "○ ") +
              k +
              "</span><span>" +
              (o.issues?.[k] ? esc(o.issues[k]) : k === "Disk"
                ? esc(v)
                : v
                  ? "Last OK · " + fmt(v)
                  : "Not checked") +
              "</span></div>",
          )
          .join("") +
        "</div>" + (!o.demo ? btn("testAI", "Test AI connection") + " " + btn("sampleAI", "Test EN + ES samples") : ""),
    ) +
    "</div>" +
    panel(
      "Recent activity",
      d.length
        ? events(d)
        : empty(
            "No activity yet",
            "Events will appear after the monitor starts.",
          ),
      btn("page", "All activity →", "Activity"),
    )
  );
}
function events(rows) {
  return table(
    "Time|Level|Action|Group|Outcome|Details",
    rows.map((r, i) =>
      row(
        [
          fmt(r.ts),
          esc(r.level || "info"),
          esc(r.action || "system"),
          r.group_id || "—",
          pill(r.outcome || "logged"),
          esc(r.message),
        ],
        "event",
        i,
      ),
    ),
  );
}
function filters(fields) {
  return (
    '<div class="tools" data-filter><input id="q" type="search" placeholder="Search…" aria-label="Search">' +
    fields
      .map(([k, name]) =>
        sel(
          k,
          [
            ...new Set(
              dRows()
                .map((r) => String(r[k] ?? ""))
                .filter(Boolean),
            ),
          ],
          null,
          name,
        ),
      )
      .join("") +
    (page === "Leads"
      ? '<input id="date" type="date" aria-label="Date">'
      : "") +
    '</div><div id="results"></div>'
  );
}
let filtered = [];
function dRows() {
  return page === "Activity" ? (tab === "sent" ? d.sent : d.events) : d;
}
function filter() {
  if (!$("#results")) return;
  filtered = dRows().filter(
    (r) =>
      all("[data-filter] select").every(
        (s) => !s.value || s.value === String(r[s.id]),
      ) &&
      (!$("#date")?.value || dateKey(r.created_at) === $("#date").value) &&
      JSON.stringify(r).toLowerCase().includes($("#q").value.toLowerCase()),
  );
  $("#results").innerHTML =
    page === "Activity"
      ? events(filtered)
      : table(
          "Time|Group|Author|Lang|Equipment|Origin|Destination|Urgency|Confidence|Status|Post",
          filtered.map((r) => {
            let c = JSON.parse(r.classification_json);
            return row(
              [
                fmt(r.created_at),
                esc(r.name),
                "<b>" + esc(r.author_name) + "</b>",
                esc(r.language.toUpperCase()),
                esc(r.equipment),
                esc(r.origin),
                esc(r.destination),
                esc(c.urgency),
                Math.round(c.confidence * 100) + "%",
                pill(r.status),
                link(r.url),
              ],
              "lead",
              r.id,
            );
          }),
        );
}
function link(url) {
  return /^https:\/\/www\.facebook\.com\/groups\//.test(url)
    ? '<a rel="noreferrer" target="_blank" href="' + esc(url) + '">Open ↗</a>'
    : "—";
}
function lead(r) {
  modal(
    r.author_name,
    "<b>" +
      esc(r.name) +
      "</b> · " +
      link(r.url) +
      "<blockquote>" +
      esc(r.text || "Text expired") +
      "</blockquote><details><summary>Classification JSON</summary><pre>" +
      esc(JSON.stringify(JSON.parse(r.classification_json), null, 2)) +
      "</pre></details><h3>Approval history</h3>" +
      (r.draft
        ? "<blockquote>" +
          esc(r.draft) +
          "</blockquote>Created " +
          fmt(r.created) +
          " · " +
          esc(r.decision) +
          " · " +
          esc(r.approved_by || "Awaiting review") +
          "<p>" +
          esc(r.final_text) +
          (r.sent_at ? " • Sent " + fmt(r.sent_at) : "") +
          "</p>"
        : "<p>No draft recorded.</p>") +
      r.history
        .map(
          (x) =>
            "<p>" +
            fmt(x.ts) +
            " · " +
            esc(x.status) +
            " · " +
            esc(x.source) +
            "</p>",
        )
        .join("") +
      "<label>Status &nbsp; " +
      sel("state", statuses, r.status) +
      '</label><label>Notes<textarea id="notes">' +
      esc(r.notes) +
      "</textarea></label>" +
      btn("saveLead", "Save lead", r.id, "primary") +
      '<hr><h3>Review category</h3><div class="tools">' +
      sel("cat", categories) +
      btn("label", "Add to labeled set", r.id) +
      "</div>",
  );
}
function approvals() {
  return d.length
    ? '<div class="grid">' +
        d
          .map(
            (r) =>
              '<article><div class="between">' +
              pill(r.type + " · " + r.language.toUpperCase()) +
              '<b data-exp="' +
              r.expires +
              '"></b></div><h2 style="margin-top:14px">' +
              esc(r.name) +
              "</h2><p>" +
              esc(r.author_name || "Group rules") +
              " · Promo " +
              esc(r.promo_policy) +
              " · Comments " +
              (r.comments ? "allowed" : "withheld") +
              '</p><blockquote class="limit">' +
              esc(r.text || r.rules_text) +
              "</blockquote><h3>" +
              (r.type === "join"
                ? "Approved answers · remove entries only"
                : "Draft") +
              "</h3><textarea " +
              (r.type === "join" ? 'aria-label="Approved answers"' : "") +
              ' id="draft' +
              r.id +
              '">' +
              esc(r.draft) +
              '</textarea><div class="tools">' +
              btn("approve", "Approve", r.id, "primary") +
              btn("edit", "Edit and approve", r.id) +
              btn("skip", "Skip", r.id) +
              '</div><div class="tools">' +
              btn("block-group", "Block group", r.group_id, "danger") +
              (r.post_id
                ? btn("block-author", "Block author", r.id, "danger")
                : "") +
              "</div></article>",
          )
          .join("") +
        "</div>"
    : panel(
        "Approval queue",
        empty("Queue is clear", "Phase " + o.phase + " · No pending actions."),
      );
}

function groups() {
  let disc = tab === "discover" && o.phase >= 3;
  let rows = d.filter((r) =>
    disc ? r.status === "candidate" : r.status !== "candidate",
  );
  let actions = (r) =>
    disc
      ? btn("join", "Queue for join", r.id, "primary")
      : btn("groupDetail", "Manage", r.id);
  return (
    '<div class="tools">' +
    (o.monitor ? "<span>" + esc(o.monitorName) + " / " +
      esc(o.reason || o.state === "PAUSED" ? o.state : o.monitor) +
      " / Next eligible visit " + fmt(o.next) + "</span>" : "") +
    btn("tab", "My groups", "", !disc ? "primary" : "") +
    (!o.demo && o.phase === 0 && rows.some(r => r.status === "joined")
      ? btn("chooseFacebook", "Test Facebook connection") +
        btn("chooseScan", "Scan now", "", "primary") +
        (o.monitor ? btn("stop", "Stop monitoring", "", "danger") : btn("chooseMonitor", "Start monitoring"))
      : "") +
    (o.phase >= 3
      ? btn("tab", "Discovery", "discover", disc ? "primary" : "")
      : "") +
    "</div>" +
    panel(
      disc ? "Candidate groups" : "Registered groups",
      rows.length
        ? table(
            "Group|Language|Members|Score|Status|Promo|Rules checked|Posts seen|Leads|Replies|Last visit|Actions",
            rows.map((r) =>
              row(
                [
                  "<b>" +
                    esc(r.name) +
                    '</b><br><span class="meta">' +
                    r.priority +
                    " priority</span>",
                  esc(r.language),
                  r.members?.toLocaleString() || "—",
                  esc(r.score),
                  pill(r.status),
                  esc(r.manual || r.promo_policy),
                  fmt(r.rules_checked_at),
                  r.seen,
                  r.found,
                  r.replies,
                  fmt(r.last_visit),
                  actions(r),
                ],
                "groupDetail",
                r.id,
              ),
            ),
          )
        : empty(
            disc ? "No candidates yet" : "No registered groups",
            "Register only groups you have joined manually.",
          ),
      disc ? "" : btn("add", "＋ Add group", "", "primary"),
    )
  );
}
function groupDetail(r) {
  modal(
    r.name,
    link(r.url) +
      "<p>" +
      esc(r.status) +
      " · " +
      esc(r.language) +
      " · Score " +
      esc(r.score) +
      '</p><div class="tools">' +
      sel("prio", ["high", "normal", "low"], r.priority) +
      btn("priority", "Set priority", r.id) +
      '</div><div class="tools">' +
      sel(
        "policy",
        ["unclear", "restricted", "forbidden", "allowed"],
        r.manual || r.promo_policy,
      ) +
      btn("policy", "Set promo policy", r.id) +
      '</div><p>The automated rules check must also allow promotion.</p><h3>Group rules</h3><blockquote class="limit">' +
      esc(r.rules_text || "Not checked yet") +
      '</blockquote><div class="tools">' +
      (r.status === "joined"
        ? btn("disable", "Disable monitoring", r.id) +
          (o.phase >= 3 ? btn("promo", "Queue promo", r.id) : "")
        : r.status === "disabled"
          ? btn("enable", "Enable monitoring", r.id)
          : "") +
      btn("block-group", "Block group", r.id, "danger") +
      "</div>",
  );
}
function settings() {
  let key = tab || "company";
  return (
    '<div class="tools">' +
    ["company", "limits", "queries", "answers"]
      .map((k, i) =>
        btn(
          "tab",
          [
            "Company profile",
            "Limits & hours",
            "Search queries",
            "Join answers",
          ][i],
          k,
          k === key ? "primary" : "",
        ),
      )
      .join("") +
    "</div>" +
    panel(
      "Configuration · " + key + ".yaml",
      "<p>" +
        {
          company:
            "Replace all placeholders. Include only verified claims. Keep phone numbers and pricing in quotes.",
          limits:
            "Hard caps per day: 200 visits, 15 comments, 5 posts, 5 joins. Allow at least 3 days between group posts and 14 days per author. Confidence floors are 0.80 and 0.90. Relaxing limits requires 14 clean days.",
          queries:
            "One bilingual search phrase per list item. Used from phase 3.",
          answers:
            "Map exact question labels to truthful, pre-approved answers under en and es.",
        }[key] +
        "</p>" +
        (key === "company"
          ? d.missing.length
            ? "<details><summary>" +
              d.missing.length +
              " incomplete fields · View checklist</summary>" +
              d.missing.map(esc).join(" • ") +
              "</details>"
            : pill("Profile complete")
          : "") +
        '<textarea id="config" class="code" spellcheck="false" aria-label="YAML">' +
        esc(d.configs[key]) +
        '</textarea><div class="tools">' +
        btn("saveConfig", "Validate & save", key, "primary") +
        btn("reset", "Discard changes") +
        "</div><p>Company or answer changes cancel queued approvals. Never put credentials in YAML.</p>",
    )
  );
}
function evaluation() {
  let r = d.report;
  return (
    panel(
      "Labeled posts · " + d.count,
      '<p>CSV columns: text, language, category. Import replaces the current set. Use 100 or more real examples per language including negatives.</p><div class="tools"><input type="file" id="csv" accept=".csv" aria-label="Labeled CSV">' +
        btn("upload", "Import CSV") +
        btn(
          "evaluate",
          d.running ? "Evaluating…" : "Run evaluation",
          "",
          "primary",
          d.running || !d.count ? "disabled" : "",
        ) +
        "</div>" +
        (d.progress
          ? "<p>Progress · " +
            esc(
              Array.isArray(d.progress) ? d.progress.join(" / ") : d.progress,
            ) +
            "</p>"
          : ""),
      pill(r?.passed ? "90% gate met" : "Gate pending"),
    ) +
    (r
      ? panel(
          "Driver needs a load",
          table(
            "Language|Examples|Precision|Recall|TP|FP|FN|TN",
            Object.entries(r.metrics).map(([lang, m]) =>
              row([
                lang.toUpperCase(),
                m.n,
                (m.precision * 100).toFixed(1) + "%",
                (m.recall * 100).toFixed(1) + "%",
                m.tp,
                m.fp,
                m.fn,
                m.tn,
              ]),
            ),
          ),
        ) +
        panel(
          "Misclassified posts · " + r.errors.length,
          r.errors
            .map(
              (e) =>
                "<details><summary>" +
                esc(
                  e.language +
                    " · " +
                    e.expected +
                    " → " +
                    e.predicted +
                    " (" +
                    e.detected +
                    ")",
                ) +
                "</summary><blockquote>" +
                esc(e.text) +
                "</blockquote></details>",
            )
            .join("") || "<p>No mismatches.</p>",
        )
      : panel(
          "Evaluation results",
          empty(
            "No results yet",
            "Synthetic examples cannot certify the live classifier.",
          ),
        ))
  );
}
function phase() {
  const next = o.phase + 1;
  return panel(
    "Phase " +
      o.phase +
      " · " +
      [
        "Setup",
        "Read-only monitor",
        "Draft replies",
        "Posts and joins",
        "Limited autonomy",
      ][o.phase],
    (o.phase === 4
      ? "<p>Final phase. Only qualified high-confidence replies can be automatic.</p>"
      : "<p>Requirements for phase " +
        next +
        "</p>" +
        d
          .map(
            ([name, value, ok]) =>
              '<div class="between check"><b class="' +
              (ok ? "" : "danger") +
              '">' +
              (ok ? "✓ " : "○ ") +
              esc(name) +
              "</b>" +
              esc(value) +
              "</div>",
          )
          .join("")) +
      '<div class="tools">' +
      (o.phase ? btn("back", "Go back one phase", o.phase - 1) : "") +
      (next <= 4
        ? btn(
            "advance",
            "Advance to phase " + next,
            next,
            "primary",
            o.demo || d.some((r) => !r[2]) ? "disabled" : "",
          )
        : "") +
      "</div><p>Advancing confirms the account is healthy, group rules are respected and the PRD criteria have been reviewed. Rolling back cancels pending sends.</p>",
  );
}
function render() {
  switch (page) {
    case "Overview":
      return home();
    case "Review":
      return panel(
        "Review only (latest 100)",
        "<p>These posts need manual review. No replies or approvals are available here.</p>" +
          table("Seen|Group|Language|Post", d.map(r =>
            row([fmt(r.seen_at), esc(r.name), esc(r.language), esc(r.text)]))),
        btn("page", "Back to leads", "Leads"),
      );
    case "Leads":
      return panel(
        "Lead register · " + d.length,
        d.length
          ? filters([
              ["status", "Status"],
              ["language", "Language"],
              ["name", "Group"],
            ])
          : empty(
              "No leads yet",
              "Phase " + o.phase + " · " + o.total + " posts seen",
            ),
        btn("page", "Review only", "Review") + btn("export", "Export CSV"),
      );
    case "Approvals":
      return approvals();
    case "Groups":
      return groups();
    case "Activity":
      return panel(
        "Activity history",
        '<div class="tools">' +
          btn("tab", "All events", "", tab !== "sent" ? "primary" : "") +
          btn("tab", "Sent actions", "sent", tab === "sent" ? "primary" : "") +
          "</div>" +
          filters([
            ["level", "Level"],
            ["action", "Action"],
            ["group_id", "Group"],
          ]),
      );
    case "Settings":
      return settings();
    case "Evaluation":
      return evaluation();
    case "Phase":
      return phase();
  }
}
function download() {
  const fields = [
    "created_at",
    "name",
    "author_name",
    "language",
    "equipment",
    "origin",
    "destination",
    "status",
    "url",
    "notes",
    "text",
    "classification_json",
  ];
  const safe = (x) => {
    let s = String(x ?? "");
    return (
      '"' + (/^\s*[=+\-@]/.test(s) ? "'" : "") + s.replaceAll('"', '""') + '"'
    );
  };
  const csv = [
    fields.join(","),
    ...filtered.map((r) =>
      fields.map((k) => safe(k === "created_at" ? fmt(r[k]) : r[k])).join(","),
    ),
  ].join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\ufeff" + csv], { type: "text/csv" }),
  );
  a.download = "indus-leads.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
document.addEventListener("input", (e) => {
  if (e.target.closest("[data-filter]")) filter();
  if (e.target.matches("#config,[id^=draft],#csv")) dirty = true;
});
document.addEventListener("click", async (e) => {
  if (!e.target.closest("aside,#menu")) $("aside").classList.remove("open");
  const el = e.target.closest("[data-act]");
  if (!el || e.target.closest("a")) return;
  let op = el.dataset.act,
    id = el.dataset.id,
    i = Number(id);
  if (["page", "tab", "reset"].includes(op)) {
    if (
      dirty &&
      op !== "reset" &&
      page !== "Overview" &&
      !confirm("Discard unsaved changes?")
    )
      return;
    dirty = false;
    if (op === "page") {
      page = id;
      tab = "";
      $("aside").classList.remove("open");
      window.scrollTo(0, 0);
    } else if (op === "tab") tab = id;
    await refresh(true);
    return;
  }
  if (op === "pause")
    return act(op, {
      value: ["1", "4", "tomorrow"][$("#duration").selectedIndex],
    });
  if (["chooseFacebook", "chooseScan", "chooseMonitor"].includes(op)) {
    const [task, title] = {
      chooseFacebook: ["facebookCheck", "Test Facebook connection"],
      chooseScan: ["scanNow", "Scan now"],
      chooseMonitor: ["startMonitor", "Start monitoring"],
    }[op];
    const ai = task !== "facebookCheck";
    return modal(title,
      '<label>Registered group<select id="checkGroup">' +
      d.filter(r => r.status === "joined").map(r =>
        '<option value="' + Number(r.id) + '">' + esc(r.name) + '</option>').join("") +
      '</select></label><p>' +
      (task === "startMonitor" ? "Repeat during active hours while this dashboard server runs. Stop from Overview. " : "One visit. ") +
      "Up to five posts per visit. No replies or Telegram messages.</p>" +
      (ai ? "<p>New post text goes to your AI provider and may consume tokens. Posts and leads are saved locally.</p>" :
        "<p>No AI requests. Only the group URL and counts are logged locally.</p>") +
      '<label><input type="checkbox" id="accessOk"> I have permission for ' +
      (ai ? "this access, storage and AI processing." : "this automated read-only check.") +
      '</label><br>' + btn(task, ai ? title : "Run read-only test", "", "primary"));
  }
  if (op === "sampleAI") {
    if (!confirm("Classify two synthetic posts with the configured AI provider? Uses tokens, sends no Facebook data and saves no leads.")) return;
    el.disabled = true;
    await act(op);
    el.disabled = false;
    return;
  }
  if (["testAI", "facebookCheck", "scanNow", "startMonitor"].includes(op)) {
    if (op !== "testAI" && !$("#accessOk").checked) return alert("Confirm permission first.");
    const label = el.textContent;
    el.disabled = true;
    el.textContent = "Working…";
    await act(op, op === "testAI" ? {} : {id: Number($("#checkGroup").value),
      authorized: true, share: op !== "facebookCheck"});
    el.disabled = false;
    el.textContent = label;
    return;
  }
  if (op === "resume" && o.state === "HARD-STOPPED")
    return modal(
      "Confirm account health",
      "<p>" +
        esc(o.reason) +
        '</p><label><input id="checked" type="checkbox"> I checked Facebook manually and the account is fine</label>' +
        btn("confirmResume", "Resume", "", "primary"),
    );
  if (op === "confirmResume") {
    if ($("#checked").checked) return act("resume", { checked: true });
    return alert("Confirm the account check first.");
  }
  if (op === "lead") return lead(d.find((r) => r.id === i));
  if (op === "saveLead")
    return act("lead", {
      id: i,
      value: $("#state").value,
      notes: $("#notes").value,
    });
  if (op === "label") return act(op, { id: i, value: $("#cat").value });
  if (op === "export") return download();
  if (op === "edit") return act(op, { id: i, value: $("#draft" + id).value });
  if (
    op === "approve" &&
    $("#draft" + id).value !== d.find((r) => r.id === i).draft
  )
    return alert("Use Edit and approve to submit changes.");
  if (op === "event") {
    const r = (page === "Overview" ? d : filtered)[i];
    modal(
      "Activity details",
      "<p>" +
        fmt(r.ts) +
        " · " +
        esc(r.action) +
        "</p><pre>" +
        esc(r.message) +
        '</pre><div id="proof">No screenshot recorded.</div>',
    );
    if (r.shot) {
      let res = await fetch("/shot/" + encodeURIComponent(r.shot), {
        headers: headers(),
      });
      if (res.ok) {
        const img = new Image();
        img.src = URL.createObjectURL(await res.blob());
        img.onload = () => URL.revokeObjectURL(img.src);
        $("#proof").replaceChildren(img);
      } else $("#proof").textContent = "Screenshot unavailable or expired.";
    }
    return;
  }
  if (op === "add")
    return modal(
      "Add a joined group",
      '<p>Register a Facebook group you already belong to.</p><div class="tools"><input id="groupUrl" placeholder="https://www.facebook.com/groups/…" style="width:100%"><input id="groupName" placeholder="Group name">' +
        sel("lang", ["auto", "en", "es"]) +
        btn("register", "Register group", "", "primary") +
        "</div>",
    );
  if (op === "register")
    return act("group", {
      value: $("#groupUrl").value.trim(),
      name: $("#groupName").value,
      language: $("#lang").value,
    });
  if (op === "groupDetail") return groupDetail(d.find((r) => r.id === i));
  if (op === "priority" || op === "policy")
    return act(op, {
      id: i,
      value: $(op === "policy" ? "#policy" : "#prio").value,
    });
  if (op === "saveConfig")
    return act("config", { name: id, value: $("#config").value });
  if (op === "upload") {
    let file = $("#csv").files[0];
    if (file && confirm("Replace current labels?"))
      return act("labels", { value: await file.text() });
    return;
  }
  if (op === "evaluate") {
    if (
      confirm(
        o.demo
          ? "Run synthetic demo evaluation?"
          : "I confirm these are real owner labels and approve sending the texts to the configured provider.",
      )
    )
      return act(op, { checked: true });
    return;
  }
  if (op === "back") return act("phase", { id: i });
  if (op === "advance")
    return modal(
      "Advance to phase " + i,
      "<p>Confirm every PRD criterion, including zero restrictions. Type " +
        i +
        ' below.</p><input id="typed" inputmode="numeric">' +
        (i === 4
          ? '<label><input type="checkbox" id="opt"> Enable automatic high-confidence replies only</label>'
          : "") +
        btn("confirmPhase", "Confirm", id, "primary"),
    );
  if (op === "confirmPhase")
    return act("phase", {
      id: i,
      value: $("#typed").value,
      opt: $("#opt")?.checked,
    });
  if (op.startsWith("block") && !confirm("Permanently suppress this target?"))
    return;
  await act(op, { id: i });
});
function countdown() {
  all("[data-exp]").forEach((el) => {
    let n = Math.max(0, Math.floor(+el.dataset.exp - Date.now() / 1000));
    el.textContent = n
      ? "Expires in " +
        Math.floor(n / 3600) +
        "h " +
        Math.floor((n % 3600) / 60) +
        "m " +
        (n % 60) +
        "s"
      : "Expired";
  });
}
setInterval(countdown, 1000);
setInterval(() => refresh(), 5000);
refresh(true);
