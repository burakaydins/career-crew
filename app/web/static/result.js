"use strict";
// The result screen: what the posting asks against the CV, the documents as pages, and
// what to check before sending. Loaded before app.js and uses its helpers at call time.

const DOCS = [["cv", "CV", "cv.md"], ["letter", "Ön yazı", "cover_letter.md"],
  ["interview", "Mülakat", "interview.md"], ["report", "Rapor", "report.md"]];
let resTexts = {};
let resDoc = "cv";

function inline(node, text) {
  for (const part of text.replace(/`([^`]*)`/g, "$1").split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/)) {
    if (/^\*\*.+\*\*$/.test(part)) node.append(el("strong", "", part.slice(2, -2)));
    else if (/^\*[^*].*\*$/.test(part)) node.append(el("em", "", part.slice(1, -1)));
    else if (part) node.append(document.createTextNode(part));
  }
  return node;
}

// The small Markdown subset the documents use, built node by node (never as HTML).
function renderPage(target, text, changedSince) {
  const old = changedSince === undefined ? null : new Set(changedSince.split("\n").map((l) => l.trim()));
  target.replaceChildren();
  let list = null, table = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const bullet = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (!bullet) list = null;
    if (!line.startsWith("|")) table = null;
    if (!line || /^(-{3,}|\*{3,}|_{3,})$/.test(line)) continue;
    let node, m;
    if (line.startsWith("|")) {
      if (/^\|[\s:|-]+\|?$/.test(line)) continue;
      const head = !table;
      if (head) { table = el("table"); target.append(table); }
      node = el("tr");
      for (const cell of line.replace(/^\||\|$/g, "").split("|")) node.append(inline(el(head ? "th" : "td"), cell.trim()));
      table.append(node);
    } else if ((m = line.match(/^(#+)\s+(.*)$/))) {
      node = inline(el("h" + Math.min(4, m[1].length + 1)), m[2]);
      target.append(node);
    } else if (bullet) {
      if (!list) { list = el("ul"); target.append(list); }
      node = inline(el("li"), bullet[1]);
      list.append(node);
    } else {
      node = inline(el("p"), line.replace(/^>\s?/, ""));
      target.append(node);
    }
    if (old && !old.has(line)) node.classList.add("add");
  }
}

function showDoc(id) {
  resDoc = id;
  document.querySelectorAll("#res-tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.doc === id)));
  $("#res-diff-wrap").hidden = id !== "cv" || !originalCv;
  renderPage($("#res-doc"), resTexts[id] || "", id === "cv" && $("#res-diff").checked ? originalCv : undefined);
}
// $ comes from app.js, which is not loaded yet at this point.
document.querySelector("#res-diff").addEventListener("change", () => showDoc(resDoc));

function renderDownloads(files, dir) {
  const box = $("#res-downloads");
  box.replaceChildren();
  const have = new Set(files.filter((f) => f.folder === "output").map((f) => f.name));
  for (const [stem, label] of [["cv", "CV"], ["cover_letter", "Ön yazı"], ["interview", "Mülakat notu"], ["report", "Rapor"]]) {
    const formats = [["pdf", "PDF"], ["docx", "Word"], ["md", "metin"]].filter(([ext]) => have.has(`${stem}.${ext}`));
    if (!formats.length) continue;
    const group = el("span", "download");
    group.append(el("span", "", label));
    for (const [ext, name] of formats) {
      const a = el("a", "", name);
      a.href = `/api/runs/${runId}/files/output/${stem}.${ext}?download=1`;
      a.setAttribute("download", `${stem}.${ext}`);
      a.setAttribute("aria-label", `${label} indir (${name})`);
      group.append(a);
    }
    box.append(group);
  }
  const add = el("button", "secondary", "Başvurularıma ekle");
  add.type = "button";
  add.addEventListener("click", async () => {
    add.disabled = true;
    const res = await fetch("/api/applications", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dir }) });
    $("#res-note").textContent = res.ok ? "Listeye eklendi." : (await res.json().catch(() => ({}))).detail || "Eklenemedi.";
    add.disabled = res.ok;
  });
  if (config.memory) box.append(add);
}

function resetResult() {
  $("#result").hidden = true;
  $("#process").open = true;
  $("#process-summary").hidden = true;
  $("#res-lessons").replaceChildren();
  $("#res-note").textContent = "";
  $("#res-diff").checked = false;
  resTexts = {};
}

// Returns false when there is nothing to show, so the old finish banner is used instead.
async function showResult() {
  const ticket = runId;
  const res = await fetch(`/api/runs/${runId}/summary`);
  if (!res.ok) return false;
  const data = await res.json();
  const files = await (await fetch(`/api/runs/${runId}/files`)).json();
  const texts = await Promise.all(DOCS.map(([, , name]) => getText(`/files/output/${name}`)));
  const original = await getText("/cv/original");
  if (ticket !== runId) return false;
  if (original) originalCv = original;

  $("#res-title").textContent = data.converged ? "CV'n hazır" : "CV hazır, ama göndermeden önce bakman gerekenler var";
  const bits = [[data.title, data.company].filter(Boolean).join(", "), `İşveren puanı ${data.score}/100`];
  $("#res-sub").textContent = bits.filter(Boolean).join(" · ");
  renderDownloads(files, data.dir);

  for (const [box, rows] of [[$("#res-fit"), data.fit], [$("#res-health"), data.health]]) {
    box.replaceChildren();
    for (const r of rows) {
      const li = el("li", r.ok === true ? "found" : r.ok === false ? "missing" : "check-it");
      const head = el("div", "req-head");
      head.append(el("span", "mark", r.ok === true ? "✓" : r.ok === false ? "–" : "?"), el("strong", "", r.label), el("span", "value", r.value));
      li.append(head);
      if (r.note) li.append(el("p", "hint", r.note));
      box.append(li);
    }
  }

  const reqs = $("#res-reqs");
  reqs.replaceChildren();
  for (const r of data.requirements) {
    const li = el("li", r.found ? "found" : "missing");
    const head = el("div", "req-head");
    head.append(el("span", "mark", r.found ? "✓" : "–"), el("strong", "", r.term), el("span", "badge", r.group));
    li.append(head, el("p", "hint", r.found ? r.line : "CV'de yok, eklenmedi."));
    reqs.append(li);
  }

  const tabs = $("#res-tabs");
  tabs.replaceChildren();
  DOCS.forEach(([id, label], i) => {
    if (!texts[i]) return;
    resTexts[id] = texts[i];
    const b = el("button", "", label);
    b.type = "button";
    b.dataset.doc = id;
    b.setAttribute("role", "tab");
    b.addEventListener("click", () => showDoc(id));
    tabs.append(b);
  });
  showDoc("cv");

  const ul = $("#res-findings");
  ul.replaceChildren();
  for (const f of data.findings) ul.append(el("li", f.severity === "error" ? "e" : "w", `${f.doc}: ${f.message}`));
  if (!data.findings.length) ul.append(el("li", "", "Kod kontrolleri bir sorun bulmadı."));

  $("#result").hidden = false;
  $("#process").open = false;
  $("#process-summary").hidden = false;
  $("#new-run").hidden = false;
  window.scrollTo(0, 0); // the live conversation had scrolled the page down
  return true;
}
