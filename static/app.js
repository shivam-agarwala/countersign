"use strict";
// Two sides in one page. Vendor pages (apply, change, track) never show an internal reason. The rest is procurement's.
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cap = s => s[0].toUpperCase() + s.slice(1), plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const when = t => new Date(t * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const took = ms => ms == null ? "" : ms < 1 ? "under 1 ms" : ms < 1000 ? ms + " ms" : (ms / 1000).toFixed(1) + " s";
const WORD = { approved: "Approved", pending: "Pending", rejected: "Rejected", failed: "Could not process", running: "Checking", queued: "Waiting its turn" }, BUSY = ["queued", "running"];
const main = $("#main"); let timer, view = 0;  // view changes on every navigation, so late answers for an old page are dropped

// ---------- talking to the server
const wire = {
  async call(method, path, body, files) {
    let r, o = { method };
    if (files && Object.keys(files).length) { o.body = new FormData(); o.body.append("body", JSON.stringify(body || {})); for (const k in files) o.body.append(k, files[k]); }
    else if (body) { o.body = JSON.stringify(body); o.headers = { "Content-Type": "application/json" }; }
    try { r = await fetch("/api/" + path, o); } catch { throw new Error("The server did not answer. Check your connection and try again."); }
    const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "That did not work. Try again."); return j;
  },
  image: p => "/api/" + p,
  async file(p, name) { const r = await fetch("/api/" + p); return new File([await r.blob()], name, { type: "application/pdf" }); },
};
const nav = { here: () => location.hash.slice(1), go: p => { if (location.hash === "#" + p) route(); else location.hash = p; }, link: p => `${location.origin}${location.pathname}#${p}` };
const get = p => wire.call("GET", p), post = (p, b, f) => wire.call("POST", p, b, f), go = nav.go;
function toast(t) { const e = $("#toast"); e.textContent = t; e.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove("on"), 4500); }
async function copy(t, ok) { try { await navigator.clipboard.writeText(t); toast(ok); } catch { toast("Your browser blocked copying. Select the text instead."); } }
const busyButton = async (b, fn) => { b.disabled = true; try { await fn(); } catch (e) { toast(e.message); } finally { b.disabled = false; } };

// ---------- questions, shared by the form, the bank change and the correction page
const HALF = new Set(["city", "postcode", "phone", "email", "website", "started", "account_number", "bank_code", "sign_name", "sign_role", "staff_name", "staff_relation"]);
const TYPE = { email: "email", remit_email: "email", phone: "tel" }, AUTO = { legal_name: "organization", contact_name: "name", email: "email", phone: "tel", city: "address-level2", postcode: "postal-code", address: "street-address" };
function question(s, value) {
  const d = document.createElement("div"), id = "q_" + s.key, opt = s.need === "good" ? ` <span class="opt">(optional)</span>` : "", help = s.help ? `<p class="help" id="h_${s.key}">${esc(s.help)}</p>` : ""; d.className = "q" + (HALF.has(s.key) ? " half" : ""); d.dataset.key = s.key;
  if (s.choices === "tick") d.innerHTML = `<label class="tick"><input type="checkbox" name="${s.key}" ${value === "yes" ? "checked" : ""}><span>${esc(s.label)}</span></label>`;
  else if (s.choices && Object.keys(s.choices).length <= 4) d.innerHTML = `<span class="label" id="l_${s.key}">${esc(s.label)}${opt}</span>${help}<div class="pick" role="radiogroup" aria-labelledby="l_${s.key}">${Object.entries(s.choices).map(([k, n]) => `<label><input type="radio" name="${s.key}" value="${k}" ${k === value ? "checked" : ""}>${esc(n)}</label>`).join("")}</div>`;
  else if (s.choices) d.innerHTML = `<label for="${id}">${esc(s.label)}${opt}</label>${help}<select id="${id}" name="${s.key}"><option value="">Choose one</option>${Object.entries(s.choices).map(([k, n]) => `<option value="${k}" ${k === value ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
  else d.innerHTML = `<label for="${id}"><span>${esc(s.label)}</span>${opt}</label>${help}<input id="${id}" name="${s.key}" type="${TYPE[s.key] || "text"}" value="${esc(value)}" maxlength="250" autocomplete="${AUTO[s.key] || "off"}" ${s.help ? `aria-describedby="h_${s.key}"` : ""}>`;
  return d;
}
function say(q, kind, text) { let m = $(".msg", q); const i = $("input,select", q); if (!text) { m?.remove(); i.removeAttribute("aria-invalid"); return; } if (!m) { m = document.createElement("p"); q.append(m); } m.className = "msg " + kind; if (m.textContent !== text) m.textContent = text; kind === "bad" ? i.setAttribute("aria-invalid", "true") : i.removeAttribute("aria-invalid"); }
const paper = (d, f) => `<label class="paper ${f ? "has" : ""}" data-slot="${d.slot}"><b>${esc(d.label)}${d.need === "good" ? ` <span class="opt">(optional)</span>` : ""}</b><em>${f ? "Replace" : "Choose file"}</em><span>${f ? esc(f.name) : esc(d.help)}</span>${f || !d.why ? "" : `<span>${esc(d.why)}</span>`}<input type="file" accept="application/pdf,image/jpeg,image/png,.pdf" aria-label="${esc(cap(d.label))}"></label>`;
function papers(root, list, held, changed) {
  root.innerHTML = list.map(d => paper(d, held[d.slot])).join("");
  $$(".paper", root).forEach(l => { const slot = l.dataset.slot, take = f => { if (!f) return; if (!/pdf|jpeg|png/.test(f.type) && !/\.(pdf|jpe?g|png)$/i.test(f.name)) return toast("Send a PDF, JPG or PNG."); if (f.size > 10485760) return toast("That file is larger than 10 MB."); held[slot] = f; papers(root, list, held, changed); $(`[data-slot=${slot}] input`, root).focus(); changed?.(); };
    $("input", l).onchange = e => take(e.target.files[0]); l.ondragover = e => { e.preventDefault(); l.classList.add("over"); }; l.ondragleave = () => l.classList.remove("over"); l.ondrop = e => { e.preventDefault(); l.classList.remove("over"); take(e.dataTransfer.files[0]); }; });
}
const readAnswers = root => Object.fromEntries($$("[name]", root).filter(i => i.type !== "radio" || i.checked).map(i => [i.name, i.type === "checkbox" ? (i.checked ? "yes" : "") : i.value.trim()]));

/* Shows exactly the questions that apply. The server says which, so the form and the checks cannot disagree. Existing
   inputs are left in place when the list changes, so nobody loses their cursor. */
class Form {
  constructor(root, form, extra = {}, onPlan) { Object.assign(this, { root, form, extra, onPlan, seen: new Set(), filter: () => true, n: 0 }); root.addEventListener("input", e => { if (!e.target.name) return; this.read(); clearTimeout(this.t); this.t = setTimeout(() => this.plan(), 450); }); root.addEventListener("change", e => { if (!e.target.name) return; this.seen.add(e.target.name); clearTimeout(this.t); this.plan(); }); }
  read() { Object.assign(this.form, readAnswers(this.root)); }
  async plan() { const n = ++this.n; if (this.root.children.length) this.read(); const p = await post("plan", { form: this.form, ...this.extra }); if (n !== this.n) return; this.p = p; this.draw(); this.onPlan?.(p); }
  draw() {
    const list = this.p.fields.filter(this.filter); let at = null; const keep = new Set(list.map(s => s.key));
    $$(".q", this.root).forEach(q => keep.has(q.dataset.key) || q.remove());
    for (const s of list) { let q = $(`[data-key=${s.key}]`, this.root); if (!q) { q = question(s, this.form[s.key] ?? ""); at ? at.after(q) : this.root.prepend(q); } else if (!s.choices) { const l = $("label span", q); if (l.textContent !== s.label) l.textContent = s.label; } at = q; this.tell(s, q); }
    const same = $("[data-key=account_holder]", this.root); if (same && this.p.name && !$(".same", same)) { const b = document.createElement("button"); b.type = "button"; b.className = "link same small"; b.textContent = "Same as our legal name"; b.onclick = () => { $("input", same).value = this.p.name; this.plan(); }; same.append(b); }
  }
  blank(s) { return s.need === "must" && !this.form[s.key]; }
  tell(s, q) { const on = this.seen.has(s.key); say(q, on && (s.problem || this.blank(s)) ? "bad" : s.warning && on ? "warn" : "good", on ? s.problem || (this.blank(s) ? s.choices === "tick" ? "Tick to continue." : "We need this one." : s.warning) || (s.key === "tax_id" ? this.p.known.join(". ") : "") : ""); }
  async ready() { clearTimeout(this.t); await this.plan(); const list = this.p.fields.filter(this.filter); list.forEach(s => this.seen.add(s.key)); this.draw(); const bad = list.find(s => s.problem || this.blank(s)); if (bad) { const i = $(`[data-key=${bad.key}] :is(input,select)`, this.root); i.focus(); i.closest(".q").scrollIntoView({ block: "center" }); } return !bad; }
}

// ---------- the vendor: registration, one step at a time
const DRAFT = "countersign-draft"; let prefill = null;
const saved = { get() { try { return JSON.parse(sessionStorage.getItem(DRAFT)) || {}; } catch { return {}; } }, set(v) { try { sessionStorage.setItem(DRAFT, JSON.stringify(v)); } catch {} }, clear() { try { sessionStorage.removeItem(DRAFT); } catch {} } };
async function apply(v, token) {
  const s = await get("invite/" + token); if (v !== view) return; portal(s.buyer, "Vendor registration");
  const draft = prefill?.form ? {} : saved.get(), form = prefill?.form || draft.form || {}, held = prefill?.files || {}, sample = prefill?.key || draft.sample; prefill = null; form.country ||= "IN";
  const ids = Object.keys(s.steps); let at = Math.min(draft.at || 0, ids.length - 1), reached = Math.max(at, draft.reached || 0, sample && !draft.form ? ids.length - 1 : 0), before = null;
  const INTRO = { business: "This takes about five minutes. We only ask what applies to your business.", contact: "The person we should talk to.", tax: "We compare these with your documents, and with the tax register.", bank: "Where we should pay you. The account should be in the name of your business.", papers: "A clear photo or a PDF of each. Up to 10 MB.", confirm: "Check your answers, then sign." };
  main.innerHTML = `<ol class="trail"></ol><div class="wizard"><form class="sheet" id="wiz" novalidate><h1></h1><p class="soft" id="intro"></p><div id="recap"></div><div class="qs" id="qs"></div><div id="pp"></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps"><button type="button" id="back">Back</button><button class="primary" id="next"></button></div></form><aside class="aside"><h2>What you will need</h2><p class="soft small">This list follows your answers.</p><ul class="need"></ul></aside></div>`;
  const store = () => saved.set({ form, at, reached, sample });
  const side = p => { const now = p.documents.filter(d => d.need === "must"); $(".need").innerHTML = now.map(d => `<li class="${held[d.slot] ? "has" : ""} ${before && !before.has(d.slot) ? "new" : ""}"><b>${esc(d.label)}</b><span class="soft">${esc(d.why)}</span></li>`).join(""); before = new Set(now.map(d => d.slot)); };
  const F = new Form($("#qs"), form, {}, p => { side(p); store(); if (ids[at] === "papers") papers($("#pp"), p.documents, held, () => side(F.p)); if (ids[at] === "confirm") recap(p); });
  const recap = p => { const g = {}; for (const q of p.fields) if (q.step !== "confirm" && form[q.key] && !["yes", "no"].includes(form[q.key])) (g[q.step] ||= []).push(q.choices ? q.choices[form[q.key]] : form[q.key]); $("#recap").innerHTML = `<div class="recap">${ids.slice(0, 5).map((k, i) => `<div><b>${esc(s.steps[k])}</b><span>${k === "papers" ? esc(p.documents.filter(d => held[d.slot]).map(d => cap(d.label)).join(", ") || "None yet") : esc((g[k] || []).join(", "))}</span><button type="button" class="link" data-to="${i}">Change</button></div>`).join("")}</div>`; $$("[data-to]").forEach(b => b.onclick = () => show(+b.dataset.to)); };
  const missing = () => F.p.documents.filter(d => d.need === "must" && !held[d.slot]);
  const show = async i => { at = i; reached = Math.max(reached, i); const k = ids[i]; F.filter = q => q.step === k; if (k === "bank") form.bank_country ||= form.country; if (k === "confirm" && !form.sign_name) form.sign_name = form.contact_name || "";
    $("#qs").innerHTML = ""; $("#pp").innerHTML = ""; $("#recap").innerHTML = ""; $("#ferr").hidden = true; $("#wiz h1").textContent = s.steps[k]; $("#intro").textContent = INTRO[k]; $("#back").hidden = !i; $("#next").textContent = k === "confirm" ? "Send registration" : "Continue";
    $(".trail").innerHTML = ids.map((x, n) => `<li class="${n < reached && n !== at ? "done" : ""}"><button type="button" ${n === at ? 'aria-current="step"' : ""} ${n > reached ? "disabled" : ""} aria-label="Step ${n + 1}: ${esc(s.steps[x])}">${esc(s.steps[x])}</button></li>`).join(""); $$(".trail button").forEach((b, n) => b.onclick = () => { F.read(); show(n); });
    await F.plan(); scrollTo({ top: 0 }); };
  const stop = t => { $("#ferr").textContent = t; $("#ferr").hidden = false; };
  $("#back").onclick = () => { F.read(); show(at - 1).catch(e => stop(e.message)); };
  $("#wiz").onsubmit = async e => { e.preventDefault(); const b = $("#next"); b.disabled = true; $("#ferr").hidden = true;
    try { if (!await F.ready()) return;
      if (ids[at] === "papers" && missing().length) { missing().forEach(d => $(`[data-slot=${d.slot}]`).classList.add("gone")); return stop(`Add your ${missing().map(d => d.label).join(", and your ")}.`); }
      if (at < ids.length - 1) return await show(at + 1);
      const early = F.p.fields.find(q => q.step !== "confirm" && (q.problem || F.blank(q))); if (early) { await show(ids.indexOf(early.step)); await F.ready(); return; }
      if (missing().length) { await show(ids.indexOf("papers")); missing().forEach(d => $(`[data-slot=${d.slot}]`).classList.add("gone")); return stop("Files are not kept when a page reloads. Please add them again."); }
      const need = new Set(F.p.documents.map(d => d.slot)), r = await post("submissions", { form, sample, invite: token }, Object.fromEntries(Object.entries(held).filter(([k]) => need.has(k)))); saved.clear(); go("/track/" + r.token);
    } catch (x) { stop(x.message); } finally { b.disabled = false; } };
  await show(at);
}

// ---------- the vendor: a new bank account
async function change(v, id) {
  const x = await get("vendors/" + id); if (v !== view) return; const { buyer } = await get("setup"); if (v !== view) return; portal(buyer, "Bank account change");
  const held = {}, form = { country: x.country, bank_country: "IN" };
  main.innerHTML = `<div class="track"><h1>Change the bank account for ${esc(x.legal_name)}</h1><p class="lede">We pay the account ending ${esc(x.account_number.slice(-4))} today. That continues until we have called you on ${esc(x.phone)}, the number we already hold.</p><form class="panel" id="chg" novalidate><div class="qs" id="qs"></div><div id="pp"></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps"><button type="button" id="testfill" hidden>Use the test change</button><button class="primary">Send request</button></div></form><p class="demo">Demo only: <a href="#/vendors">back to the vendor list</a></p></div>`;
  const F = new Form($("#qs"), form, { kind: "bank_change", vendor: id }, p => papers($("#pp"), p.documents, held)); await F.plan(); if (v !== view) return;
  get(`vendors/${id}/test`).then(t => { const b = $("#testfill"); if (!b) return; b.hidden = false; b.onclick = () => busyButton(b, async () => { Object.assign(form, t.form); held.bank = await wire.file(`vendors/${id}/test/bank.pdf`, "bank.pdf"); $("#qs").innerHTML = ""; await F.plan(); }); }).catch(() => {});
  $("#chg").onsubmit = async e => { e.preventDefault(); const er = $("#ferr"); er.hidden = true; const b = $("#chg .primary"); b.disabled = true;
    try { if (!await F.ready()) return; const gone = F.p.documents.filter(d => d.need === "must" && !held[d.slot]); if (gone.length) throw new Error(`Add your ${gone.map(d => d.label).join(", and your ")}.`); go("/track/" + (await post(`vendors/${id}/bank`, { form }, held)).token); } catch (y) { er.textContent = y.message; er.hidden = false; } finally { b.disabled = false; } };
}

// ---------- the vendor: where is my application? The same link is used to send what is missing.
async function track(v, token) {
  const q = await get("track/" + token); if (v !== view) return; const chg = q.kind === "bank_change"; portal(q.buyer, chg ? "Bank account change" : "Vendor registration");
  const n = q.asks.length, thing = chg ? "account change" : "registration", hello = q.contact ? `, ${esc(q.contact)}` : "";
  const T = { checking: [`Checking your ${thing}`, "This usually takes less than a minute. You can close this page and come back to it."], asked: [n === 1 ? "We need one thing from you" : `We need ${n} things from you`, `Everything else you sent for ${esc(q.name || "your business")} is saved.`],
    review: [`Thank you${hello}. A person is reviewing your ${thing}`, "This is a normal part of our checks. You do not need to do anything. " + (chg ? "Until it is finished, we keep paying the account we already have." : "Please do not start work or ship goods until you hear from us.")],
    approved: chg ? ["Your new account is set up", `We will pay the account ending ${esc(q.account)} from now on.`] : [`You are set up as a vendor${hello}`, `${esc(q.buyer)} can now send you purchase orders. We will pay the account ending ${esc(q.account)}.`],
    again: ["We could not start your registration", q.message.map(esc).join("</p><p class='lede'>")], declined: [`We are not able to complete your ${thing}`, "If you think this is a mistake, reply to our email and a person will look at it."] }[q.state];
  const mid = { checking: ["busy", "Checks running", "Your answers are compared with your documents."], asked: ["now", "Waiting for you", "Send what is listed above."], review: ["now", "With our team", "We will email you when it is done."], approved: ["done", "Checked", "Everything agrees."], again: ["stop", "Could not be checked", "You can apply again."], declined: ["stop", "Checked", ""] }[q.state];
  main.innerHTML = `<div class="track"><h1>${T[0]}</h1><p class="lede">${T[1]}</p>${n ? `<ol class="asks ${n === 1 ? "one" : ""}">${q.asks.map(a => `<li>${esc(a)}</li>`).join("")}</ol><form class="panel" id="fix" novalidate><div class="qs" id="qs"></div><div id="pp"></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps">${q.test_fix ? `<button type="button" id="test">Use the test correction</button>` : ""}<button class="primary">Send</button></div></form>` : ""}
    ${q.state === "again" ? `<p style="margin-top:20px"><button class="primary" id="reapply">Apply again</button></p>` : ""}
    <ol class="path"><li class="done"><b>Received</b><span>${when(q.sent)}${q.round > 1 ? `. You have replied ${q.round === 2 ? "once" : q.round - 1 + " times"}.` : ""}</span></li><li class="${mid[0]}"><b>${mid[1]}</b><span>${mid[2]}</span></li>${["again", "declined"].includes(q.state) ? "" : `<li class="${q.state === "approved" ? "done" : ""}"><b>${chg ? "New account in use" : "Ready to supply"}</b><span>${q.state === "approved" ? when(q.updated) : ""}</span></li>`}</ol>
    ${q.run ? `<p class="demo">Demo only: <a href="#/check/${q.run}">see what procurement sees</a></p>` : ""}</div>`;
  if (q.state === "checking") timer = setTimeout(() => track(v, token).catch(e => toast(e.message)), 1000);
  if (q.state === "review") timer = setTimeout(() => track(v, token).catch(() => {}), 8000);
  if ($("#reapply")) $("#reapply").onclick = async () => go("/apply/" + (await get("invite")).token);
  if (!n) return;
  const held = {}, qs = $("#qs"), send = async (p, b, f) => { try { await post(p, b, f); scrollTo({ top: 0 }); await track(v, token); } catch (e) { $("#ferr").textContent = e.message; $("#ferr").hidden = false; } };
  q.fields.forEach(s => qs.append(question(s, s.value))); papers($("#pp"), q.documents, held);
  $("#fix").onsubmit = e => { e.preventDefault(); send("track/" + token, { form: readAnswers(qs) }, held); };
  if ($("#test")) $("#test").onclick = () => send(`track/${token}/test`);
}

// ---------- procurement: inbox
let filter = "all";
async function inbox(v) {
  const { runs: rows, remind_after_days: days } = await get("submissions"); if (v !== view) return;
  const n = s => rows.filter(r => r.status === s).length, us = rows.filter(r => r.waiting_on === "us"), them = rows.filter(r => r.waiting_on === "vendor"), other = rows.length - n("approved") - n("pending") - n("rejected"), auto = rows.filter(r => r.status === "approved" && !r.review).length, show = rows.filter(r => filter === "all" || r.status === filter);
  const name = r => esc(r.name || "Unnamed vendor") + (r.kind === "bank_change" ? " (bank change)" : ""), seg = (k, c, l) => c ? `<i class="${k}" style="flex:${c}" title="${c} ${l}">${c}</i>` : "";
  setBadge(us.length);
  if (!rows.length) { main.innerHTML = `<h1>The form is a claim. The documents are the evidence.</h1><p class="lede">Countersign checks one against the other before a new vendor can be paid. Then it approves, asks for exactly what is missing, or stops it.</p><div class="start"><div><h2>Watch it work</h2><p>Seventeen made-up vendors, honest and otherwise. Send one and follow every check as it runs.</p><a class="button primary" href="#/tests">Pick a test vendor</a></div><div><h2>Register as a vendor</h2><p>Open the form a vendor sees. It works on a phone, and what you send lands here.</p><button data-invite>Invite a vendor</button></div></div>`; return invites(); }
  main.innerHTML = `<div class="head"><div><h1>${us.length ? `${plural(us.length, "vendor")} ${us.length > 1 ? "need" : "needs"} a decision from you` : "Nothing needs a decision from you"}</h1><p class="lede">${rows.length} submitted. ${auto} approved without a person. ${them.length} waiting for the vendor to reply.</p></div><button class="primary" data-invite>Invite a vendor</button></div>
    <div class="split" role="img" aria-label="${n("approved")} approved, ${n("pending")} pending, ${n("rejected")} rejected">${seg("approved", n("approved"), "approved")}${seg("pending", n("pending"), "pending")}${seg("rejected", n("rejected"), "rejected")}${seg("other", other, "in progress or failed")}</div><div class="key"><span style="--c:var(--ok)">Approved</span><span style="--c:var(--canary-deep)">Pending</span><span style="--c:var(--no)">Rejected</span>${other ? `<span style="--c:#aab6b8">In progress or failed</span>` : ""}</div>
    ${us.length ? `<section class="section"><h2>Waiting on us</h2><div class="queue">${us.map(r => `<a href="#/check/${r.id}"><strong>${name(r)}</strong><span>${esc(r.headline)}</span><span>${esc(r.owner)}</span></a>`).join("")}</div></section>` : ""}
    ${them.length ? `<section class="section"><h2>Waiting on the vendor</h2><div class="queue calm">${them.map(r => `<a href="#/check/${r.id}"><strong>${name(r)}</strong><span>${esc(r.headline)}</span><span>Remind on ${new Date((r.updated + days * 86400) * 1000).toLocaleDateString([], { day: "numeric", month: "short" })}</span></a>`).join("")}</div></section>` : ""}
    <section class="section"><div class="row"><h2>All submissions</h2><div class="row filters">${["all", "approved", "pending", "rejected"].map(f => `<button data-f="${f}" aria-pressed="${filter === f}">${f === "all" ? "All" : WORD[f]}</button>`).join("")}<a class="button" href="/api/export.csv">Download CSV</a></div></div>
    <div class="scroll"><table class="list"><thead><tr><th>Received</th><th>Vendor</th><th>Status</th><th>Reason</th><th class="num">Attempts</th><th class="num">Work time</th></tr></thead><tbody>${show.map(r => `<tr><td>${when(r.created)}</td><td><a href="#/check/${r.id}">${name(r)}</a><small>${esc(r.vendor_id || r.country)}</small></td><td><span class="pill ${r.status}">${WORD[r.status]}</span>${r.review ? "<small>by a reviewer</small>" : ""}</td><td>${esc(r.stage || r.headline || r.error)}${r.status === "approved" && r.conditions.length ? `<small>${plural(r.conditions.length, "condition")} attached</small>` : ""}</td><td class="num">${r.round}</td><td class="num">${took(r.ms)}</td></tr>`).join("") || `<tr><td colspan="6">No vendors with this status.</td></tr>`}</tbody></table></div></section>`;
  $$("[data-f]").forEach(b => b.onclick = () => { filter = b.dataset.f; clearTimeout(timer); inbox(v).then(() => $(`[data-f="${filter}"]`)?.focus()); }); invites();
  timer = setTimeout(() => { if (!$("dialog[open]")) return inbox(v).catch(() => {}); }, rows.some(r => BUSY.includes(r.status)) ? 700 : 6000);
}
function invites() { $$("[data-invite]").forEach(b => b.onclick = () => busyButton(b, async () => { const p = "/apply/" + (await get("invite")).token; $("#invitelink").textContent = nav.link(p); $("#openinvite").href = "#" + p; $("#copyinvite").onclick = () => copy(nav.link(p), "Link copied"); $("#invite").showModal(); })); }

// ---------- procurement: test vendors
async function tests(v) {
  const s = await get("setup"); if (v !== view) return;
  const G = { straight: "Straight through", completeness: "Completeness: something is missing or wrong", consistency: "Consistency: the pieces disagree", credibility: "Credibility: the papers agree, the world does not" };
  main.innerHTML = `<div class="head"><div><h1>Test vendors</h1><p class="lede">Send puts the papers straight in, as an email would. Fill opens the vendor's form with the same answers, and the form catches some mistakes before they are sent.</p></div><button id="all">Send all ${s.tests.length}</button></div>
  <div class="packs">${Object.entries(G).map(([g, t]) => `<section><h2>${t}</h2>${s.tests.filter(x => x.group === g).map(x => `<div class="pack"><div><strong>${esc(x.title)}</strong>${x.star ? `<span class="star">In the demo</span>` : ""}<p>${esc(x.about)}</p><small>Expected: ${esc(x.expect)}${x.done ? ". Already sent, so sending again shows what happens to a repeat" : ""}</small></div><div class="row"><button data-fill="${x.key}" aria-label="Fill the form: ${esc(x.title)}">Fill</button><button class="primary" data-go="${x.key}" aria-label="Send: ${esc(x.title)}">Send</button></div></div>`).join("")}</section>`).join("")}</div>`;
  $$("[data-go]").forEach(b => b.onclick = () => busyButton(b, async () => go("/check/" + (await post("tests/" + b.dataset.go)).id)));
  $$("[data-fill]").forEach(b => b.onclick = () => busyButton(b, async () => { const key = b.dataset.fill, x = await get("tests/" + key), files = {}; for (const f of x.files) files[f] = await wire.file(`tests/${key}/${f}.pdf`, f + ".pdf"); prefill = { form: x.form, files, key }; go("/apply/" + (await get("invite")).token); }));
  $("#all").onclick = e => busyButton(e.target, async () => { for (const x of s.tests) await post("tests/" + x.key); go("/"); });
}

// ---------- procurement: one submission
const WATCH = { tax: { tax_id: ["tax_number", "identity"], legal_name: ["tax_name", "register_name"], status: ["tax_status", "register_status"] }, pan: { pan: ["pan_number", "identity", "entity"], legal_name: ["pan_name"] }, bank: { account_holder: ["holder", "bank_holder", "third_party"], account_number: ["bank_account_number", "bank_real_name", "bank_invalid", "blocked", "shared_account", "staff", "bank_numbers"], bank_code: ["bank_bank_code", "bank_numbers"] }, msme: { udyam: ["msme"], enterprise_type: ["msme"] }, payee_letter: { payee: ["payee_letter", "third_party"], legal_name: ["paper_name"] } };
const OTHER = { legal_name: ["paper_name"], valid_until: ["expired", "in_date", "expiring"] }, RANK = ["reject", "person", "vendor", "pass"], STAGE_DOC = { identity: "tax", compare: "pan", bank: "bank", known: "bank", outside: "bank" };
const LEAD_DOC = { blocked: "bank", bank_real_name: "bank", bank_invalid: "bank", outside_down: "bank", holder: "bank", shared_account: "bank", staff: "bank", bank_country: "bank", bank_change: "bank", third_party: "payee_letter", bank_account_number: "bank", bank_bank_code: "bank", pan_number: "pan", pan_name: "pan", entity: "pan", msme: "msme", expired: "licence", no_gstin: "declaration" };
const all = r => r.stages.flatMap(s => s.checks);
function docView(r, slot, fresh) {
  const d = r.documents[slot]; if (!d) return `<div class="page blank">Opening the documents</div>`; if (d.error) return `<div class="page blank">${esc(d.error)}</div>`;
  const w = WATCH[d.values.doc_type] || OTHER, name = r.doc_names[d.values.doc_type]?.toLowerCase();
  const st = f => { const seen = all(r).filter(c => (w[f] || []).includes(c.id) && (c.id !== "blocked" || (c.facts.links || []).includes("bank account")) && (!["paper_name", "expired", "in_date", "expiring"].includes(c.id) || c.title.toLowerCase() === name)).map(c => c.status); return RANK.find(x => seen.includes(x)) || ""; };
  return Array.from({ length: d.pages }, (_, i) => `<div class="page"><img src="${wire.image(`submissions/${r.id}/page/${slot}/${i}?r=${d.round}`)}" alt="${esc(cap(r.doc_names[slot]))}, page ${i + 1}">${Object.entries(d.boxes).filter(([f, b]) => b.page === i && w[f]).map(([f, b]) => `<span class="box ${st(f)}" style="left:${b.x0 * 100 - .5}%;top:${b.y0 * 100 - .4}%;width:${(b.x1 - b.x0) * 100 + 1}%;height:${(b.y1 - b.y0) * 100 + .8}%"></span>`).join("")}${!i && ["approved", "pending", "rejected"].includes(r.status) ? `<span class="stamp ${r.status} ${fresh ? "fresh" : ""}">${WORD[r.status].toUpperCase()}</span>` : ""}</div>`).join("");
}
function claims(r) {
  if (!r.matrix.length) return ""; const cols = Object.entries({ tax: "Tax document", pan: "PAN document", bank: "Bank proof", outside: "Outside records" }).filter(([k]) => r.matrix.some(m => m.cells[k]));
  return `<div class="claims"><table><caption>Claim against evidence</caption><thead><tr><th></th><th>Form says</th>${cols.map(([k, n]) => `<th class="${k === "outside" ? "far" : ""}">${n}</th>`).join("")}</tr></thead><tbody>${r.matrix.map(m => `<tr><th scope="row">${esc(m.label)}</th><td>${esc(m.claim) || "Blank"}</td>${cols.map(([k]) => { const c = m.cells[k]; return c ? `<td class="${c.ok ? "ok" : "no"}">${c.ok ? "Same" : esc(c.value)}</td>` : `<td class="nil"></td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
}
const GLYPH = { pass: "✓", vendor: "!", person: "!", reject: "✕", failed: "✕" }, TAG = { vendor: "Vendor can fix", person: "Needs a person", reject: "Stop" }, OUT = { pending: "person", rejected: "reject" };
const stage = s => { const st = OUT[s.outcome] || s.status; return `${s.question ? `<li class="ask" role="presentation"><h2>${esc(s.question)}</h2></li>` : ""}<li class="stage ${st}"><span class="dot" aria-hidden="true">${GLYPH[st] || ""}</span><div class="top"><h3>${esc(s.title)}</h3><span class="ms">${s.status === "running" ? "Working" : took(s.ms)}</span></div>${s.summary ? `<p>${esc(s.summary)}</p>` : ""}${s.checks.length ? `<details ${s.status !== "pass" ? "open" : ""}><summary>${plural(s.checks.length, "check")}</summary><ul class="checks">${s.checks.map(c => `<li class="${c.status}"><b>${esc(c.title)}</b>${TAG[c.status] ? `<span class="tag">${TAG[c.status]}</span>` : ""}<br>${esc(c.detail)}</li>`).join("")}</ul></details>` : ""}</li>`; };
function verdict(r) {
  const d = r.decision, rv = r.review;
  if (r.status === "failed") return `<section class="verdict failed"><h2>Could not finish this check</h2><p>${esc(r.error)}</p></section>`;
  if (!d) return `<section class="verdict"><h2>${r.status === "queued" ? "Waiting for the vendor ahead of it" : "Checking this vendor"}</h2><p>${esc(r.stages.find(s => s.status === "running")?.title || "Starting")}</p></section>`;
  const asked = r.asked && r.status === "pending";
  return `<section class="verdict ${r.status}"><strong>${WORD[r.status]}${rv ? ", settled by a reviewer" : ""}${r.vendor_id && r.kind === "new" ? " as " + esc(r.vendor_id) : ""}</strong><h2>${esc(d.headline)}</h2><p>${esc(d.reason)}</p><dl>${rv ? `<dt>Reviewer</dt><dd>${esc(rv.reason)}</dd>` : asked ? `<dt>Asked</dt><dd>${esc(r.asked.text)}</dd><dt>Next</dt><dd>Wait for the vendor to answer on their link.</dd>` : `<dt>Next</dt><dd>${esc(d.action)}</dd><dt>Who</dt><dd>${esc(d.owner)}</dd>`}${d.conditions.map(t => `<dt>${r.status === "approved" ? "Condition" : "If approved"}</dt><dd>${esc(t)}</dd>`).join("")}</dl>
    ${d.other_issues.length ? `<details open><summary>${plural(d.other_issues.length, "more problem")}</summary><ul>${d.other_issues.map(o => `<li>${esc(o)}</li>`).join("")}</ul></details>` : ""}${d.held_back.length && !asked && !rv ? `<p style="margin-top:10px">${plural(d.held_back.length, "request")} for the vendor ${d.held_back.length > 1 ? "are" : "is"} on hold until the concern above is settled.</p>` : ""}</section>`;
}
const letter = (m, link) => `<div class="note"><b>To:</b> ${esc(m.to)}\n<b>Subject:</b> ${esc(m.subject)}\n\n${esc(m.body.replace("[link]", link))}</div>`;
function after(r) {
  if (r.status === "failed" || !r.decision) return "";
  const d = r.decision, m = d.message, link = nav.link("/track/" + r.token), wait = r.status === "pending" && d.waiting_on === "vendor", stuck = all(r).some(c => c.status === "vendor") || d.lead === "existing";
  const own = `<section class="panel"><h2>${wait ? "The vendor's link asks only for this" : "The vendor's own page"}</h2><p class="soft">${wait ? "Open it to answer as the vendor would." : "They can see where things stand. It never shows the reasons above."}</p><div class="linkbox"><code>${esc(link)}</code></div><div class="row"><a class="button ${wait ? "primary" : ""}" href="#/track/${r.token}">Open as the vendor</a><button id="copylink">Copy link</button></div></section>`;
  const settle = r.status === "pending" ? `<section class="panel"><h2>Settle it yourself</h2><form id="review"><div class="pick" role="radiogroup" aria-label="What do you want to do?">${stuck ? "" : `<label><input type="radio" name="action" value="approve">Approve</label>`}${wait ? "" : `<label><input type="radio" name="action" value="ask">Ask the vendor</label>`}<label><input type="radio" name="action" value="reject">Reject</label></div><div id="how" hidden><p style="margin-top:14px"><label for="why" id="whyl" style="font-weight:650"></label></p><textarea id="why" maxlength="500"></textarea><div id="tdoc" hidden>${r.ask_account ? `<label class="tick"><input type="checkbox" id="wantacct"><span>Let them give a different bank account, with proof</span></label>` : ""}<label class="tick"><input type="checkbox" id="wantdoc"><span>Let them attach another document</span></label></div>${r.needs_call ? `<label class="tick" id="tcall" hidden><input type="checkbox" id="called"><span>${r.kind === "bank_change" ? "I called the number we already had, and they confirmed it" : "I confirmed this myself, using a number or source I found independently"}</span></label>` : ""}<p class="err" id="rerr" role="alert" hidden></p><p style="margin-top:14px"><button class="primary" id="settle"></button></p></div></form></section>` : "";
  return `${r.can_recheck ? `<section class="panel"><h2>Ask again</h2><p class="soft">The papers are saved. This runs every check again, including the outside ones.</p><p style="margin-top:12px"><button class="primary" id="recheck">Run the checks again</button></p></section>` : ""}
    ${wait ? own + settle : settle + own}
    ${m && !r.review && !r.asked ? `<section class="panel"><h2>${m.to.includes("internal") ? "Internal note" : "Message to the vendor"}</h2><p class="soft">Drafted for you. Nothing is sent from here.</p>${letter(m, link)}<button id="copy">Copy message</button></section>` : ""}
    ${d.vendor_note && !r.review && !r.asked ? `<section class="panel"><h2>What the vendor hears</h2><p class="soft">True, but it gives nothing away.</p>${letter(d.vendor_note, link)}<button id="copynote">Copy message</button></section>` : ""}
    <section class="panel"><details><summary>Everything they told us</summary><table class="fields">${r.answers.map(a => `<tr><th scope="row">${esc(a.label)}</th><td>${esc(a.value)}</td></tr>`).join("")}</table></details></section>
    <section class="panel"><h2>Audit trail</h2>${r.rounds.length ? `<p class="soft">${r.rounds.map(x => `Attempt ${x.round}: ${esc(x.headline)}.`).join(" ")} Now on attempt ${r.round}.</p>` : ""}<ul class="log">${r.log.map(l => `<li><span class="soft">${clock(l.at)}</span><span>${esc(l.text)}</span></li>`).join("")}</ul><p style="margin-top:12px"><button id="json">Download decision record</button></p></section>`;
}
async function check(v, id) {
  let last = "", live = false, tab = "tax", picked = false;
  const tick = async () => {
    const r = await get("submissions/" + id); if (v !== view) return; const busy = BUSY.includes(r.status), sig = JSON.stringify([r.status, r.round, r.stages.map(s => s.status), r.log.length]);
    if (sig !== last) {
      if (!last) main.innerHTML = `<div class="head"><h1>${esc(r.form.legal_name || "Unnamed vendor")}${r.kind === "bank_change" ? ": bank change" : ""}</h1><span class="soft">Received ${when(r.created)}</span></div><div class="run"><div class="left"><div class="tabs" role="tablist" aria-label="Documents" id="tabs"></div><div class="docwrap" id="doc"></div></div><div class="side"><div id="verdict" aria-live="polite"></div><div id="matrix"></div><ol class="stages" id="stages"></ol><div id="after"></div></div></div>`;
      last = sig; const slots = Object.keys(r.doc_names).filter(k => r.documents[k]);
      if (!picked) tab = busy ? STAGE_DOC[r.stages.find(s => s.status === "running")?.id] || tab : LEAD_DOC[r.decision?.lead] || [...(r.decision?.asks || []), ...(r.decision?.held_back || [])].flatMap(a => a.docs)[0] || (r.decision?.status === "approved" ? "bank" : "tax");
      if (slots.length && !r.documents[tab]) tab = slots[0];
      const draw = fresh => { $("#tabs").innerHTML = slots.map(s => `<button role="tab" aria-selected="${s === tab}" data-tab="${s}" class="${r.documents[s].error || (r.filed && !Object.values(r.filed).includes(s)) ? "bad" : ""}">${esc(r.doc_names[s])}</button>`).join(""); $("#doc").innerHTML = !slots.length && !busy ? `<div class="page blank">No documents were uploaded</div>` : docView(r, tab, fresh); $$("[data-tab]").forEach(b => b.onclick = () => { tab = b.dataset.tab; picked = true; draw(false); $(`[data-tab=${tab}]`).focus(); }); };
      draw(live && !busy); $("#verdict").innerHTML = verdict(r); $("#matrix").innerHTML = claims(r); $("#stages").innerHTML = r.stages.map(stage).join(""); $("#after").innerHTML = after(r); actions(r, tick); if (!busy) badge();
    }
    if (busy) { live = true; timer = setTimeout(() => tick().catch(retry), 220); }
  };
  const retry = e => { if (v !== view) return; toast(e.message); timer = setTimeout(() => tick().catch(retry), 2000); };
  await tick();
}
function actions(r, tick) {
  const link = nav.link("/track/" + r.token), on = (s, fn) => { const e = $(s); if (e) e.onclick = () => busyButton(e, fn); }, text = n => `To: ${n.to}\nSubject: ${n.subject}\n\n${n.body.replace("[link]", link)}`;
  on("#copy", () => copy(text(r.decision.message), "Message copied")); on("#copynote", () => copy(text(r.decision.vendor_note), "Message copied")); on("#copylink", () => copy(link, "Link copied"));
  on("#recheck", async () => { await post(`submissions/${r.id}/recheck`); scrollTo({ top: 0 }); await tick(); });
  on("#json", () => { const { ws, token, ...rec } = r, a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(rec, null, 2)], { type: "application/json" })); a.download = `decision-${r.id}.json`; a.click(); URL.revokeObjectURL(a.href); });
  const f = $("#review"); if (!f) return; let act;
  const L = { approve: ["Why is this fine?", "Approve vendor", "Vendor approved"], ask: ["What should they send or explain?", "Ask the vendor", "Added to the vendor's page"], reject: ["Why are you rejecting it?", "Reject vendor", "Vendor rejected"] };
  $$("[name=action]", f).forEach(i => i.onchange = () => { act = i.value; $("#how").hidden = false; $("#whyl").textContent = L[act][0]; $("#settle").textContent = L[act][1]; $("#tdoc").hidden = act !== "ask"; if ($("#tcall")) $("#tcall").hidden = act !== "approve"; $("#rerr").hidden = true; });
  f.onsubmit = async e => { e.preventDefault(); const er = $("#rerr"), b = $("#settle"); er.hidden = true; b.disabled = true; try { await post(`submissions/${r.id}/review`, { action: act, reason: $("#why").value, confirmed: !!$("#called")?.checked, document: $("#wantdoc").checked, account: !!$("#wantacct")?.checked }); toast(L[act][2]); await tick(); scrollTo({ top: 0 }); } catch (x) { er.textContent = x.message; er.hidden = false; b.disabled = false; } };
}

// ---------- procurement: vendors, connections, how it decides
async function vendors(v) {
  const { vendors: x } = await get("vendors"); if (v !== view) return;
  main.innerHTML = `<h1>Vendors</h1><p class="lede">Every new submission is compared with everyone here, including the ones we blocked. A changed bank account is checked too, and always needs a call to the number we already hold.</p><div class="scroll section"><table class="list"><thead><tr><th>ID</th><th>Vendor</th><th>Status</th><th>Tax number</th><th>We pay</th><th></th></tr></thead><tbody>${x.map(r => `<tr><td>${esc(r.vendor_id)}</td><td>${esc(r.legal_name)}<small>${esc(r.trade_name)}</small></td><td><span class="pill ${r.status === "blocked" ? "rejected" : "approved"}">${r.status === "blocked" ? "Blocked" : "Approved"}</span></td><td>${esc(r.tax_id || r.pan)}</td><td>ending ${esc(r.account_number.slice(-4))}${r.history.length ? `<small>before: ${r.history.map(h => "ending " + esc(h.account_number.slice(-4))).join(", ")}</small>` : ""}</td><td>${r.status === "blocked" ? esc(r.note) : `<a href="#/change/${r.vendor_id}">Change bank account</a>`}${r.run_id ? `<small><a href="#/check/${r.run_id}">See the decision</a></small>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
}
async function connections(v) {
  const c = await get("connections"); if (v !== view) return; const st = (on, t) => `<p class="state ${on ? "on" : "off"}">${t}</p>`;
  const field = (n, l, val) => `<div class="q"><label for="${n}">${l}</label><input id="${n}" value="${esc(val)}" maxlength="80"></div>`, tool = (what, inner, label) => `<form data-try="${what}">${inner}<p style="margin-top:14px"><button class="primary">${label}</button></p><div aria-live="polite"></div></form>`;
  main.innerHTML = `<h1>Connections</h1><p class="lede">Papers can be faked, so the last word comes from outside. No answer is not a yes: if a source is silent, nobody is approved on it.</p><div class="links">
    <section class="panel"><h2>EU tax register</h2>${st(true, "Connected. The EU's own free service")}<p class="soft small" style="margin-top:4px">Used for vendors in Germany, France, the Netherlands and Ireland.</p>${tool("eu", field("eu_a", "VAT number", "IE6388047V"), "Look it up live")}</section>
    <section class="panel"><h2>Sanctions lists</h2>${st(c.sanctions.on, c.sanctions.on ? `Loaded, ${c.sanctions.count.toLocaleString()} names from the US government's combined list` : "Not ready: " + esc(c.sanctions.why))}<p class="soft small" style="margin-top:4px">Every business, owner and account holder is compared. A match goes to a person.</p>${tool("sanctions", field("sanctions_a", "Name", "Brindle Packaging Pvt Ltd"), "Check the name")}</section>
    <section class="panel"><h2>Indian tax register and banks</h2>${st(c.india.on, c.india.on ? `Connected to ${esc(c.india.name)}` : "Not connected")}<p class="soft small" style="margin-top:4px">${c.india.on ? "Used for every Indian vendor outside the test set." : "Needs an account with Cashfree. Set CASHFREE_CLIENT_ID and CASHFREE_CLIENT_SECRET on the server. Until then, real Indian vendors go to a person."}</p>${c.india.on && c.india.test ? tool("gstin", field("gstin_a", "GSTIN", "29AAICP2912R1ZR"), "Look up GSTIN") + tool("bank", field("bank_a", "Account number", "026291800001191") + field("bank_b", "IFSC", "YESB0000262"), "Look up account") : ""}</section>
    <section class="panel"><h2>Document reader</h2>${st(c.reader.on, c.reader.on ? `Connected to ${esc(c.reader.name)}` : "Pattern reader, no AI key set")}<p class="soft small" style="margin-top:4px">The AI only reads. It never decides. Every value it reports must be found on the page, or a person looks.</p></section>
    <section class="panel"><h2>Test vendors</h2>${st(true, "Demo registry")}<p class="soft small" style="margin-top:4px">Our made-up vendors do not exist in any real register, so a local file answers for them. Each result names its source.</p></section></div>`;
  $$("[data-try]").forEach(f => f.onsubmit = async e => { e.preventDefault(); const w = f.dataset.try, out = $("[aria-live]", f), b = $("button", f); b.disabled = true; const t0 = performance.now();
    try { const x = await post("try/" + w, { a: $(`#${w}_a`).value, b: $(`#${w}_b`)?.value }); const rows = w === "sanctions" ? [["Result", x.state === "clear" ? "No match" : x.state === "hit" ? x.hits.map(h => `${h.listed}, ${h.score}% alike. ${h.about ? cap(h.about) + ". " : ""}${h.source}`).join("; ") : x.why]] : [["Result", { found: "Registered", missing: "Not registered", down: "No answer", valid: "Account exists", invalid: "No such account", bad_ifsc: "No such IFSC", blocked: "Blocked" }[x.state]], ["Legal name", x.legal_name || x.name], ["Status", x.status], ["Address", x.address], ["Reason", x.why]];
      out.innerHTML = `<table class="fields" style="margin-top:14px">${rows.filter(y => y[1]).map(([k, y]) => `<tr><th scope="row">${k}</th><td>${esc(y)}</td></tr>`).join("")}</table><p class="soft small" style="margin-top:6px">${esc(x.source)}. ${took(Math.round(performance.now() - t0))}.</p>`; } catch (y) { out.innerHTML = `<p class="err">${esc(y.message)}</p>`; } b.disabled = false; });
}
async function rules(v) {
  main.innerHTML = `<div class="prose"><h1>AI reads. Fixed rules decide.</h1><p class="lede">Three checks, cheapest first. Then one of three answers, and always a next step.</p>
  <section class="panel"><h2>The three checks</h2><ol><li><b>Completeness.</b> Is every answer here, in the right format? Is each file the document it should be, and still in date? We ask only what applies to this vendor.</li><li><b>Consistency.</b> Do the form, the documents and the numbers describe one business? Numbers must match exactly. Names may differ in spelling, but not in type of business.</li><li><b>Credibility.</b> Do our records and the outside world back it up? First our own blocked vendors, duplicates and staff. Then the tax register, the bank and the sanctions lists. Outside lookups come last because some cost money.</li></ol></section>
  <section class="panel"><h2>Approved</h2><p>Everything agrees, and the outside sources confirm it. Some approvals carry a condition, such as paying a small enterprise within 45 days.</p></section>
  <section class="panel"><h2>Pending, waiting on the vendor</h2><p>Anything an honest vendor can fix. Their link asks for only that and keeps the rest. After three attempts a person calls instead.</p></section>
  <section class="panel"><h2>Pending, waiting on us</h2><p>Anything that could be fraud, or needs judgement. The vendor hears that a review is under way, not why, because the reason would teach a fraudster what to change. A person can approve, reject, or ask the vendor a question.</p></section>
  <section class="panel"><h2>Rejected</h2><ul><li>Uses the tax number, PAN or bank account of a vendor we blocked.</li><li>The tax registration is cancelled or suspended.</li><li>There is no valid tax identity at all, typed or on paper. They can apply again.</li></ul></section>
  <section class="panel"><h2>Family of our staff</h2><p>Who owns the business never counts against it. If the papers are right, the vendor is approved, and we keep that employee out of its orders and payments. Saying no when our own records say yes is different. That is a false answer, so a person looks.</p></section>
  <section class="panel"><h2>What it does not do</h2><ul><li>It does not judge whether paper looks forged. It asks the source, and treats editing traces in a file as a hint only.</li><li>If a thief opens an account in exactly the same name, the bank check passes. A call to a number found independently is the last defence.</li><li>Bank accounts outside India cannot be confirmed automatically, so those vendors always need a person.</li><li>It drafts emails. It does not send them.</li><li>Every business, number and document in the tests is made up.</li></ul></section></div>`;
}

// ---------- shell
function portal(buyer, purpose) { $("#buyer").textContent = buyer; $("#purpose").textContent = purpose; }
function setBadge(n) { const b = $("#waiting"); b.hidden = !n; b.textContent = n; b.setAttribute("aria-label", n + " waiting on us"); }
async function badge() { try { setBadge((await get("submissions")).runs.filter(r => r.waiting_on === "us").length); } catch {} }
const PAGES = { "": inbox, tests, vendors, connections, rules, check, apply, change, track }, OUTSIDE = ["apply", "change", "track"];
async function route() {
  const v = ++view; clearTimeout(timer); $$("dialog[open]").forEach(d => d.close()); const [, page = "", id] = nav.here().split("/"); document.body.classList.toggle("vendor", OUTSIDE.includes(page));
  $$(".bar nav a").forEach(a => a.getAttribute("href") === "#/" + (page === "check" ? "" : page) ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")); scrollTo(0, 0);
  try { await (PAGES[page] || inbox)(v, id); if (v === view) main.focus({ preventScroll: true }); }
  catch (e) { if (v === view) main.innerHTML = `<div class="empty"><h2>This page did not load</h2><p>${esc(e.message)}</p>${OUTSIDE.includes(page) ? "" : `<a class="button" href="#/">Go to the inbox</a>`}</div>`; }
}
$$("dialog button[value]").forEach(b => b.onclick = e => { e.preventDefault(); b.closest("dialog").close(b.value); });
$("#reset").onclick = () => $("#ask").showModal();
$("#ask").onclose = async () => { if ($("#ask").returnValue !== "yes") return; $("#ask").returnValue = ""; try { await post("reset"); setBadge(0); toast("Demo reset"); go("/"); } catch (e) { toast(e.message); } };
addEventListener("hashchange", route); route();
