"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
};

let config = { agents: {}, mode: "mock", max_mb: 10 };
let runId = null;
let source = null;
let lastEventId = -1;
let iteration = 0;
let originalCv = "";
let latestCv = "";
let cvAsked = 0; // requests for a tailored CV; a slow older answer must not replace a newer one
let cvShown = 0;

const ACCEPTED = [".md", ".txt", ".pdf", ".docx", ".png", ".jpg", ".jpeg"];
const AGENT_LABEL = { cv_writer: "CV Yazarı", letter_writer: "Mektup Yazarı", interviewer: "Mülakatçı" };
const BADGES = { paused: "duraklatıldı", pending: "bekliyor", working: "çalışıyor", done: "tamam", waiting: "onay bekliyor", rejected: "ret", failed: "hata", issue: "sorun var" };

// ---- theme -----------------------------------------------------------------
function applyTheme(t) {
  if (t) document.documentElement.setAttribute("data-theme", t);
  else document.documentElement.removeAttribute("data-theme");
}
try { applyTheme(localStorage.getItem("theme")); } catch (_) { /* storage can be blocked */ }
$("#theme-btn").addEventListener("click", () => {
  const dark = document.documentElement.getAttribute("data-theme") === "dark" ||
    (!document.documentElement.getAttribute("data-theme") && matchMedia("(prefers-color-scheme: dark)").matches);
  const next = dark ? "light" : "dark";
  applyTheme(next);
  try { localStorage.setItem("theme", next); } catch (_) { /* ignore */ }
});

// ---- upload form -----------------------------------------------------------
const picked = { ilan: null, cv: null };

function fmtSize(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }

function validateFile(file) {
  const ext = "." + file.name.split(".").pop().toLowerCase();
  if (!ACCEPTED.includes(ext)) return `Desteklenmeyen dosya türü: ${file.name}`;
  if (file.size > config.max_mb * 1048576) return `${file.name} çok büyük (${fmtSize(file.size)}), sınır ${config.max_mb} MB`;
  if (file.size === 0) return `${file.name} boş`;
  return null;
}

function showError(msg) {
  const box = $("#form-error");
  box.textContent = msg || "";
  box.hidden = !msg;
}

function setPicked(card, kind, file) {
  const err = file ? validateFile(file) : null;
  if (err) { showError(err); return; }
  showError("");
  picked[kind] = file;
  const label = $(".dz-file", card);
  label.hidden = !file;
  label.textContent = file ? `${file.name} (${fmtSize(file.size)})` : "";
  $(".clear-file", card).hidden = !file;
}

document.querySelectorAll(".drop-card").forEach((card) => {
  const kind = card.dataset.kind;
  const zone = $(".dropzone", card);
  const input = $("input[type=file]", card);
  card.dataset.mode = "file";
  card.querySelectorAll(".modes button").forEach((b) => b.addEventListener("click", () => {
    card.dataset.mode = b.dataset.mode;
    card.querySelectorAll(".modes button").forEach((o) => o.setAttribute("aria-pressed", String(o === b)));
    card.querySelectorAll("[data-input]").forEach((d) => (d.hidden = d.dataset.input !== b.dataset.mode));
    showError("");
  }));
  zone.addEventListener("click", () => input.click());
  zone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
  input.addEventListener("change", () => { if (input.files[0]) setPicked(card, kind, input.files[0]); input.value = ""; });
  ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.remove("over"); }));
  zone.addEventListener("drop", (e) => { const f = e.dataTransfer.files[0]; if (f) setPicked(card, kind, f); });
  $(".clear-file", card).addEventListener("click", () => setPicked(card, kind, null));
});
// A file dropped outside a zone would make the browser navigate away from the page.
["dragover", "drop"].forEach((t) => window.addEventListener(t, (e) => e.preventDefault()));

$("#form").addEventListener("submit", async (e) => {
  e.preventDefault();
  showError("");
  const fd = new FormData();
  for (const [kind, label] of [["ilan", "İlan"], ["cv", "CV"]]) {
    // Only what is on screen counts: something left in a hidden tab must not be sent.
    const mode = $(`.drop-card[data-kind=${kind}]`).dataset.mode;
    const text = $(`#${kind}-text`).value.trim();
    if (mode === "file" && picked[kind]) fd.append(`${kind}_file`, picked[kind]);
    else if (mode === "text" && text) fd.append(`${kind}_text`, text);
    else if (mode === "url" && $("#ilan-url").value.trim()) fd.append("ilan_url", $("#ilan-url").value.trim());
    else {
      const missing = { file: "bir dosya seç", text: "metni yapıştır", url: "adresi yaz" }[mode];
      showError(`${label} eksik: ${missing}`);
      return;
    }
  }
  fd.append("lang", $("#lang").value);
  fd.append("auto_yes", $("#auto-yes").checked ? "1" : "0");
  fd.append("pdf", $("#pdf").checked ? "1" : "0");
  fd.append("docx", $("#docx").checked ? "1" : "0");
  fd.append("theme", $("#theme").value);
  fd.append("master", $("#master").checked ? "1" : "0");
  const btn = $("#go");
  btn.disabled = true;
  try {
    const res = await fetch("/api/runs", { method: "POST", body: fd });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || `Sunucu hatası (${res.status})`);
    startRun(body.id);
  } catch (err) {
    showError(err.message);
  } finally {
    btn.disabled = false;
  }
});

// ---- steps -----------------------------------------------------------------
const STEPS = [
  { id: "read", label: "Dosyaları oku" },
  { id: "analyze", label: "İlanı analiz et", skill: "analyze_job" },
  { id: "gate", label: "İlan onayı" },
  { id: "tailor", label: "CV'yi uyarla", skill: "tailor_cv", loop: true },
  { id: "checks", label: "Kod kontrolleri", loop: true },
  { id: "verify", label: "Doğrulama", skill: "verify", loop: true },
  { id: "score", label: "Puanlama", skill: "score", loop: true },
  { id: "letter", label: "Ön yazı", skill: "write_letter" },
  { id: "interview", label: "Mülakat hazırlığı", skill: "prepare_interview" },
  { id: "report", label: "Rapor" },
];
const stepBySkill = Object.fromEntries(STEPS.filter((s) => s.skill).map((s) => [s.skill, s.id]));
stepBySkill.revise_letter = "letter";

function buildSteps() {
  const ol = $("#steps");
  ol.replaceChildren();
  for (const s of STEPS) {
    const li = el("li", "step");
    li.id = "step-" + s.id;
    li.dataset.s = "pending";
    li.append(el("span", "", s.label), el("span", "badge", BADGES.pending));
    ol.append(li);
  }
}

function setStep(id, state, badge) {
  const li = $("#step-" + id);
  if (!li) return;
  li.dataset.s = state === "issue" ? "rejected" : state;
  $(".badge", li).textContent = badge || BADGES[state];
}

// ---- chat ------------------------------------------------------------------
const chat = $("#chat");
let noScroll = false;  // set for ?adim=N so a captured frame always starts at the top
function scrollChat() { if (noScroll) return; chat.lastElementChild?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }

function agentInfo(name) {
  if (name === "code") return { name: "🧮 Kod kontrolü", color: "var(--muted)" };
  return config.agents[name] || { name: name || "", color: "var(--muted)" };
}

function bubble(agent, text, cls) {
  const info = agentInfo(agent);
  const m = el("div", "msg" + (cls ? " " + cls : ""));
  m.style.setProperty("--c", info.color);
  const who = el("div", "who");
  who.append(el("span", "dot"), el("span", "", info.name));
  // Folder paths the agents mention ("→ output/cv.md") mean nothing to the reader.
  m.append(who, el("p", "", text.replace(/\s*→\s*(?:work|output|inputs)\/[\w.-]*\w/g, "")));
  chat.append(m);
  scrollChat();
  return m;
}

function divider(text) { chat.append(el("div", "divider", text)); scrollChat(); }

const workingBubbles = {};
function clearWorking(agent) {
  workingBubbles[agent]?.remove();
  delete workingBubbles[agent];
}

// ---- job gate --------------------------------------------------------------
let openGate = null;  // close() of the gate card that still waits for an answer

function renderGate(job, auto, pool) {
  // A new review means the previous one was answered with a correction.
  if (openGate) openGate("Düzeltme gönderildi, ilan yeniden okunuyor.");
  const g = el("div", "gate");
  g.append(el("h3", "", auto ? "İlan okuması (otomatik onaylandı)" : "İlan doğru okundu mu?"));
  const dl = el("dl");
  const rows = [
    ["Pozisyon", job.title], ["Şirket", job.company], ["Seviye", job.level],
    ["Zorunlu", (job.required_skills || []).join(", ")], ["Tercih", (job.preferred_skills || []).join(", ")],
    ["Anahtar kelimeler", (job.keywords || []).join(", ")],
    ["Kişisel beceriler", (job.soft_skills || []).join(", ")], ["Eğitim", (job.education || []).join(", ")],
  ];
  for (const [k, v] of rows) { dl.append(el("dt", "", k), el("dd", "", v || "–")); }
  g.append(dl);
  if (pool) g.append(el("p", "hint", pool));
  if (!auto) {
    const actions = el("div", "actions");
    const ok = el("button", "primary", "Doğru, devam et");
    const fix = el("button", "secondary", "Düzelt");
    actions.append(ok, fix);
    const box = el("div"); box.hidden = true;
    const ta = el("textarea"); ta.rows = 3; ta.placeholder = "Neyi düzeltelim?";
    ta.setAttribute("aria-label", "Düzeltme");
    const send = el("button", "primary", "Düzeltmeyi gönder");
    box.append(ta, send);
    g.append(actions, box);
    const err = el("p", "error"); err.hidden = true; g.append(err);
    const closeGate = (text) => {
      if (openGate !== closeGate) return;
      openGate = null;
      g.classList.add("closed");
      actions.hidden = box.hidden = true;
      g.append(el("p", "hint", text));
    };
    openGate = closeGate;
    const answer = async (payload) => {
      ok.disabled = fix.disabled = send.disabled = true;
      try {
        const res = await fetch(`/api/runs/${runId}/gate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        const body = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(body.detail || `Hata (${res.status})`);
        closeGate(payload.action === "approve" ? "Onaylandı." : "Düzeltme gönderildi, ilan yeniden okunuyor.");
      } catch (e2) {
        err.textContent = e2.message; err.hidden = false;
        ok.disabled = fix.disabled = send.disabled = false;
      }
    };
    ok.addEventListener("click", () => answer({ action: "approve" }));
    fix.addEventListener("click", () => { box.hidden = false; ta.focus(); });
    send.addEventListener("click", () => { if (ta.value.trim()) answer({ action: "correct", text: ta.value.trim() }); else { err.textContent = "Neyin düzeltileceğini yaz"; err.hidden = false; } });
  }
  chat.append(g);
  scrollChat();
  if (!auto) ($("button", g)).focus({ preventScroll: true });
}

// ---- documents and scores --------------------------------------------------
function renderDoc(pre, text, other, cls) {
  const set = new Set(other.split("\n").map((l) => l.trim()).filter(Boolean));
  pre.replaceChildren();
  for (const line of text.split("\n")) {
    const span = el("span", "l" + (line.trim() && !set.has(line.trim()) ? " " + cls : ""), line || " ");
    pre.append(span);
  }
}

function renderCompare() {
  renderDoc($("#cv-before"), originalCv, latestCv, "del");
  renderDoc($("#cv-after"), latestCv, originalCv, "add");
}

async function getText(path) {
  const res = await fetch(`/api/runs/${runId}${path}`);
  return res.ok ? res.text() : null;
}

function setAts(which, value) {
  const n = parseFloat(value);
  if (Number.isNaN(n)) return;
  $(`#ats-${which}`).style.width = Math.min(100, n) + "%";
  $(`#ats-${which}-t`).textContent = "%" + n;
}

function openViewer(title, node) {
  $("#viewer-title").textContent = title;
  $("#viewer-body").replaceChildren(node);
  const d = $("#viewer");
  if (!d.open) d.showModal();
}
$("#viewer-close").addEventListener("click", () => $("#viewer").close());
$("#viewer").addEventListener("click", (e) => { if (e.target === $("#viewer")) $("#viewer").close(); });

$("#expand").addEventListener("click", () => {
  const wrap = el("div", "compare");
  for (const [title, id] of [["Orijinal", "cv-before"], ["Uyarlanmış", "cv-after"]]) {
    const col = el("div"); col.append(el("h3", "", title));
    const pre = el("pre", "doc"); pre.append(...$("#" + id).cloneNode(true).childNodes);
    col.append(pre); wrap.append(col);
  }
  openViewer("CV: önce / sonra", wrap);
});

async function loadFiles() {
  const res = await fetch(`/api/runs/${runId}/files`);
  if (!res.ok) return;
  const files = (await res.json()).filter((f) => f.folder === "output");
  const ul = $("#files");
  ul.replaceChildren();
  for (const f of files) {
    const li = el("li");
    const isPdf = f.name.endsWith(".pdf");
    const isDocx = f.name.endsWith(".docx"); // Word files cannot be shown here, only downloaded
    const view = isPdf || isDocx ? el("a", "", f.name) : el("button", "", f.name);
    if (isDocx) { view.href = `/api/runs/${runId}/files/${f.folder}/${f.name}?download=1`; }
    else if (isPdf) { view.href = `/api/runs/${runId}/files/${f.folder}/${f.name}`; view.target = "_blank"; view.rel = "noopener"; }
    else {
      view.type = "button";
      view.addEventListener("click", async () => {
        const text = await getText(`/files/${f.folder}/${f.name}`);
        const pre = el("pre", "doc"); pre.textContent = text || "";
        openViewer(f.name, pre);
      });
    }
    const dl = el("a", "", "indir");
    dl.href = `/api/runs/${runId}/files/${f.folder}/${f.name}?download=1`;
    dl.setAttribute("download", f.name);
    li.append(view, dl);
    ul.append(li);
  }
  if (!files.length) ul.append(el("li", "hint", "Dosya üretilmedi."));
}

async function showCv(path) {
  const ticket = ++cvAsked;
  const text = await getText(path);
  if (text && ticket > cvShown) { cvShown = ticket; latestCv = text; renderCompare(); }
}

async function finish(data) {
  $("#new-run").hidden = false;
  if (data) $("#score-val").textContent = data.score;
  await showCv("/files/output/cv.md");
  const report = await getText("/files/output/report.md");
  if (report) {
    const b = report.match(/ATS \(önce\) \| %([\d.]+)/), a = report.match(/ATS \(sonra\) \| %([\d.]+)/);
    if (b) setAts("before", b[1]);
    if (a) setAts("after", a[1]);
  }
  await loadFiles();
  const shown = await showResult();
  showLessons(shown ? $("#res-lessons") : chat);
  if (shown) { $("#banner").hidden = true; return; }
  const banner = $("#banner");
  banner.className = "banner ok";
  banner.textContent = data && data.converged
    ? "Bitti. CV hedefe ulaştı. Yapay zekâ çıktıları hatalı olabilir, göndermeden önce kendin kontrol et."
    : "Bitti, ama CV hedefe ulaşmadı. En iyi sürüm kullanıldı, raporu oku ve göndermeden önce kendin kontrol et.";
  banner.hidden = false;
}

// ---- lessons (memory) --------------------------------------------------------
async function showLessons(target) {
  if (!config.memory) return;
  const res = await fetch(`/api/runs/${runId}/lessons`);
  if (!res.ok) return;
  const data = await res.json();
  if (data.answered || (!data.accepted.length && !data.rejected.length)) return;
  const g = el("div", "gate");
  g.append(el("h3", "", "Hafıza: bu dersler kaydedilsin mi?"));
  g.append(el("p", "hint", "Kaydedilenler sonraki çalıştırmalarda ilgili ajana eklenir. Hiçbiri sen onaylamadan kaydedilmez."));
  const boxes = [];
  data.accepted.forEach((c, i) => {
    const label = el("label", "check");
    const cb = el("input"); cb.type = "checkbox"; cb.dataset.i = i;
    boxes.push(cb);
    label.append(cb, document.createTextNode(` ${AGENT_LABEL[c.agent] || c.agent}: ${c.text}`));
    g.append(label);
  });
  data.rejected.forEach((c) => g.append(el("p", "hint", `Elendi (${c.reason}): ${c.text}`)));
  const msg = el("p", "hint"); msg.hidden = true;
  if (data.accepted.length) {
    const actions = el("div", "actions");
    const save = el("button", "primary", "Seçilenleri kaydet");
    const skip = el("button", "secondary", "Hiçbirini kaydetme");
    const send = async (accept) => {
      save.disabled = skip.disabled = true;
      const r = await fetch(`/api/runs/${runId}/lessons`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ accept }) });
      const body = await r.json().catch(() => ({}));
      msg.hidden = false;
      msg.textContent = r.ok ? `${body.saved.length} ders kaydedildi.` + body.failed.map((f) => ` Kaydedilemedi (${f.reason}).`).join("") : (body.detail || "Hata");
      if (r.ok) actions.hidden = true; else save.disabled = skip.disabled = false;
    };
    save.addEventListener("click", () => send(boxes.filter((b) => b.checked).map((b) => Number(b.dataset.i))));
    skip.addEventListener("click", () => send([]));
    actions.append(save, skip);
    g.append(actions);
  }
  g.append(msg);
  target.append(g);
  if (target === chat) scrollChat();
}

async function loadLessonList() {
  if (!config.memory) return;
  const res = await fetch("/api/lessons");
  if (!res.ok) return;
  const list = await res.json();
  $("#lessons-box").hidden = !list.length;
  const ul = $("#lesson-list");
  ul.replaceChildren();
  for (const l of list) {
    const li = el("li");
    li.append(el("span", "", `${AGENT_LABEL[l.agent] || l.agent}: ${l.text}`));
    const del = el("button", "", "sil");
    del.type = "button";
    del.addEventListener("click", async () => { await fetch(`/api/lessons/${l.id}`, { method: "DELETE" }); loadLessonList(); });
    li.append(del);
    ul.append(li);
  }
}

async function loadPaused() {
  const res = await fetch("/api/paused");
  if (!res.ok) return;
  const list = await res.json();
  $("#paused").hidden = !list.length;
  const ul = $("#paused-list");
  ul.replaceChildren();
  for (const p of list) {
    const li = el("li");
    li.append(el("span", "", p.title ? `${p.title} (${p.dir})` : p.dir));
    const b = el("button", "", "devam et");
    b.type = "button";
    b.addEventListener("click", () => resumeRun(p.dir, b));
    li.append(b);
    ul.append(li);
  }
}

// ---- application list ------------------------------------------------------
const STATUS_LABELS = { taslak: "Taslak", gonderildi: "Gönderildi", gorusme: "Görüşme", teklif: "Teklif", ret: "Ret" };

async function boardCall(url, method, body) {
  const res = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  const note = $("#board-error");
  note.hidden = res.ok;
  if (!res.ok) note.textContent = (await res.json().catch(() => ({}))).detail || "İşlem yapılamadı";
  await loadBoard();
  return res.ok;
}

const addToBoard = (entry) => boardCall("/api/applications", "POST", entry);

async function loadBoard() {
  const res = await fetch("/api/applications");
  if (!res.ok) return;
  $("#board-box").hidden = false;
  const ul = $("#board-list");
  ul.replaceChildren();
  for (const a of await res.json()) {
    const li = el("li");
    const name = [a.company, a.position].filter(Boolean).join(", ");
    li.append(el("span", "", `${name} (${a.date})${a.note ? " · " + a.note : ""}`));
    if (/^https?:\/\//i.test(a.url)) {
      const link = el("a", "", "ilan");
      link.href = a.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      li.append(link);
    }
    const status = el("select");
    status.setAttribute("aria-label", `${name} durumu`);
    for (const [value, label] of Object.entries(STATUS_LABELS)) status.append(new Option(label, value, false, value === a.status));
    status.addEventListener("change", () => boardCall(`/api/applications/${a.id}`, "PATCH", { status: status.value }));
    const note = el("button", "", "not");
    note.type = "button";
    note.addEventListener("click", () => {
      const text = prompt("Not", a.note);
      if (text !== null) boardCall(`/api/applications/${a.id}`, "PATCH", { note: text });
    });
    const remove = el("button", "", "sil");
    remove.type = "button";
    remove.addEventListener("click", () => {
      if (confirm(`${name} listeden silinsin mi?`)) boardCall(`/api/applications/${a.id}`, "DELETE");
    });
    li.append(status, note, remove);
    ul.append(li);
  }
}

$("#board-add").addEventListener("submit", async (e) => {
  e.preventDefault();
  const added = await addToBoard({ company: $("#board-company").value, position: $("#board-position").value });
  if (added) e.target.reset();
});

async function loadHistory() {
  const res = await fetch("/api/history");
  if (!res.ok) return;
  const list = await res.json();
  $("#history").hidden = !list.length;
  $("#past-empty").hidden = !!list.length;
  const ul = $("#history-list");
  ul.replaceChildren();
  for (const h of list) {
    const li = el("li");
    li.append(el("span", "", h.title ? `${h.title} (${h.dir})` : h.dir));
    const b = el("button", "", "yeniden oynat");
    b.type = "button";
    b.addEventListener("click", () => replayRun(h.dir, b));
    li.append(b);
    if (h.interview) {
      const m = el("button", "", "mülakat yap");
      m.type = "button";
      m.addEventListener("click", () => startInterview(h.dir, m));
      li.append(m);
    }
    const t = el("button", "", "listeye ekle");
    t.type = "button";
    t.addEventListener("click", () => addToBoard({ dir: h.dir }));
    li.append(t);
    ul.append(li);
  }
}

async function replayRun(dir, button, opts) {
  if (button) button.disabled = true;
  const speed = $("#replay-speed").value;
  const payload = { dir, speed: speed === "instant" ? 1 : Number(speed), instant: speed === "instant", ...(opts || {}) };
  try {
    const res = await fetch("/api/replay", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || `Sunucu hatası (${res.status})`);
    startRun(body.id, true);
  } catch (err) {
    if (button) button.disabled = false;
    showError(err.message);
  }
}

async function resumeRun(dir, button) {
  if (button) button.disabled = true;
  try {
    const res = await fetch("/api/resume", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dir, pdf: $("#pdf").checked, docx: $("#docx").checked, theme: $("#theme").value }) });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || `Sunucu hatası (${res.status})`);
    startRun(body.id);
  } catch (err) {
    if (button) button.disabled = false;
    showError(err.message);
  }
}

// ---- event handling --------------------------------------------------------
function appendFindings(message, items) {
  if (!items.length) return;
  const ul = el("ul");
  if (items.length <= 5) {
    items.forEach((li) => ul.append(li));
    message.append(ul);
    return;
  }
  // A long list is folded: the first three stay visible, the rest opens on click.
  items.slice(0, 3).forEach((li) => ul.append(li));
  const more = el("details");
  more.append(el("summary", "", `${items.length - 3} sorun daha`));
  const rest = el("ul");
  items.slice(3).forEach((li) => rest.append(li));
  more.append(rest);
  message.append(ul, more);
}

function handle(ev) {
  const d = ev.data || {};
  switch (ev.type) {
    case "reading": setStep("read", "working"); break;
    case "run_started":
      setStep("read", "done");
      getText("/cv/original").then((t) => { originalCv = t || ""; renderCompare(); });
      break;
    case "task_started": {
      const id = stepBySkill[d.skill];
      if (id) setStep(id, "working");
      clearWorking(ev.agent);
      const info = agentInfo(ev.agent);
      workingBubbles[ev.agent] = bubble(ev.agent, "çalışıyor…", "working");
      workingBubbles[ev.agent].querySelector(".who span:last-child").textContent = info.name;
      break;
    }
    case "agent_message": {
      clearWorking(ev.agent);
      bubble(ev.agent, d.text);
      const id = stepBySkill[d.skill];
      if (id) setStep(id, d.state === "rejected" ? "rejected" : "done");
      if (d.skill === "analyze_job") { /* gate card follows */ }
      if (d.skill === "tailor_cv" && iteration) {
        showCv(`/files/work/cv_v${iteration}.md`);
      }
      if (["write_letter", "revise_letter", "prepare_interview"].includes(d.skill)) loadFiles();
      break;
    }
    case "job_fetched": {
      const m = bubble("code", `İlan sayfadan okundu: ${d.url}`, "");
      const box = el("details");
      box.append(el("summary", "", "Okunan metni göster"), el("pre", "doc", d.text));
      m.append(box);
      break;
    }
    case "checks": {
      const m = bubble("code", "", "");
      const p = $("p", m);
      p.textContent = `${d.errors.length ? d.errors.length + " sorun" : "Sorun yok"}. ATS %${d.ats_before} → %${d.ats_after}` + (d.ats_detail ? ` (${d.ats_detail})` : "");
      appendFindings(m, [...d.errors.map((x) => el("li", "e", "✗ " + x)), ...d.warnings.map((x) => el("li", "w", "! " + x))]);
      setStep("checks", d.errors.length ? "issue" : "done", d.errors.length ? d.errors.length + " sorun" : undefined);
      setAts("before", d.ats_before); setAts("after", d.ats_after);
      break;
    }
    case "doc_checks": {
      const label = d.doc === "letter" ? "Ön yazı" : "Mülakat notu";
      const m = bubble("code", "", "");
      $("p", m).textContent = `${label}: ${d.errors.length ? d.errors.length + " sorun" : "sorun yok"}.`;
      const items = [...d.errors.map((x) => el("li", "e", "✗ " + x)), ...d.warnings.map((x) => el("li", "w", "! " + x))];
      appendFindings(m, items);
      if (d.doc === "letter") setStep("letter", d.errors.length ? "issue" : "done", d.errors.length ? d.errors.length + " sorun" : undefined);
      break;
    }
    case "round_recorded": {
      $("#score-val").textContent = d.score;
      const li = el("li", "", `Tur ${d.iteration}: puan ${d.score}, ${d.errors} kod hatası, doğrulayıcı ${d.decision === "approve" ? "onay" : "ret"}`);
      $("#rounds").append(li);
      break;
    }
    case "loop_iteration":
      iteration = d.iteration;
      divider(`CV turu ${d.iteration}/${d.max}`);
      $("#round-label").textContent = `CV turu ${d.iteration}/${d.max}`;
      STEPS.filter((s) => s.loop).forEach((s) => setStep(s.id, "pending"));
      break;
    case "loop_done":
      if (d.converged) divider(`CV ${d.iteration}. turda hedefe ulaştı`);
      else if (d.stopped_early) divider("Puan artmadı, döngü erken durdu");
      break;
    case "warning": bubble("code", d.text, "warn"); break;
    case "run_paused": {
      Object.keys(workingBubbles).forEach(clearWorking);
      const banner = $("#banner");
      banner.className = "banner";
      banner.replaceChildren(document.createTextNode("Limit doldu, süreç duraklatıldı. Durum kaydedildi, limit yenilenince kaldığı yerden devam edebilirsin. "));
      const b = el("button", "primary", "Devam et");
      b.type = "button";
      b.addEventListener("click", () => resumeRun(d.run_dir.split("/").pop(), b));
      banner.append(b);
      banner.hidden = false;
      $("#new-run").hidden = false;
      STEPS.forEach((s) => { if ($("#step-" + s.id).dataset.s === "working") setStep(s.id, "paused"); });
      break;
    }
    case "run_resumed": $("#banner").hidden = true; $("#new-run").hidden = true; break;
    case "task_failed": {
      clearWorking(ev.agent);
      bubble(ev.agent, "hata: " + d.error, "err");
      const id = stepBySkill[d.skill];
      if (id) setStep(id, "failed");
      break;
    }
    case "input_required": setStep("gate", "waiting"); break;
    case "job_review": renderGate(d.job || {}, d.auto, d.pool); break;
    case "gate_passed": setStep("gate", "done"); if (openGate) openGate("Onaylandı."); break;
    case "report": setStep("report", "done"); break;
    case "run_failed": {
      if (openGate) openGate("Süreç durdu.");
      Object.keys(workingBubbles).forEach(clearWorking);
      const banner = $("#banner");
      banner.className = "banner";
      banner.textContent = "Süreç durdu: " + d.error;
      banner.hidden = false;
      $("#new-run").hidden = false;
      STEPS.forEach((s) => { if ($("#step-" + s.id).dataset.s === "working") setStep(s.id, "failed"); });
      break;
    }
    case "run_finished": finish(d); break;
  }
}

function connect() {
  if (source) source.close();
  source = new EventSource(`/api/runs/${runId}/events?after=${lastEventId}`);
  source.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.id <= lastEventId) return;
    lastEventId = ev.id;
    handle(ev);
  };
  source.addEventListener("end", () => source.close());
}

function startRun(id, replaying) {
  runId = id;
  lastEventId = -1; iteration = 0; originalCv = ""; latestCv = "";
  cvShown = cvAsked; // drop answers still on their way for the previous run
  history.replaceState(null, "", replaying ? location.pathname + location.search : "#run=" + id);
  $("#start").hidden = true;
  $("#run").hidden = false;
  $("#banner").hidden = true;
  $("#replay-note").hidden = !replaying;
  $("#new-run").hidden = true;
  $("#rounds").replaceChildren();
  $("#score-val").textContent = "–";
  setAts("before", 0); setAts("after", 0);
  $("#ats-before-t").textContent = $("#ats-after-t").textContent = "–";
  chat.replaceChildren();
  resetResult();
  renderCompare();
  buildSteps();
  connect();
}

function newRun() { history.replaceState(null, "", location.pathname); location.reload(); }
$("#new-run").addEventListener("click", newRun);
$("#res-new").addEventListener("click", newRun);

document.querySelectorAll(".tabs button").forEach((tab) => tab.addEventListener("click", () => {
  document.querySelectorAll(".tabs button").forEach((t) => t.setAttribute("aria-selected", String(t === tab)));
  document.querySelectorAll("[data-panel]").forEach((p) => (p.hidden = p.dataset.panel !== tab.dataset.tab));
}));

// ---- boot ------------------------------------------------------------------
(async function boot() {
  try {
    config = await (await fetch("/api/config")).json();
  } catch (_) {
    showError("Sunucuya ulaşılamadı. career-crew web çalışıyor mu?");
    return;
  }
  const modes = { mock: "Deneme modu (gerçek model yok)", "claude-code": "Claude aboneliği", api: "Claude API",
    openai: "OpenAI", gemini: "Gemini", ollama: "Ollama (bu bilgisayarda)" };
  $("#mode-badge").textContent = modes[config.mode] || config.mode;
  $("#lang").value = config.lang;
  document.querySelectorAll(".max-mb").forEach((n) => (n.textContent = config.max_mb));
  $("#mock-note").hidden = config.mode !== "mock";
  const q = new URLSearchParams(location.search);
  if (q.get("replay")) {
    // ?replay=KLASÖR&adim=N plays the first N events at once (used to capture frames for the README).
    const adim = q.get("adim");
    noScroll = adim !== null;
    $("#replay-speed").value = q.get("hiz") || "1";
    await replayRun(q.get("replay"), null, adim !== null ? { upto: Number(adim) } : {});
    return;
  }
  const m = location.hash.match(/^#run=([0-9a-f]{12})$/);
  if (m) {
    const res = await fetch(`/api/runs/${m[1]}`);
    if (res.ok) startRun(m[1]);
    else history.replaceState(null, "", location.pathname);
  }
  loadPaused();
  loadHistory();
  loadBoard();
  loadLessonList();
})();
