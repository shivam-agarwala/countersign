"use strict";
// Vendor pages: apply, change, track, policy. They never show an internal reason. All other pages are for procurement.
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cap = s => s[0].toUpperCase() + s.slice(1), plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const when = t => new Date(t * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const took = ms => ms == null || ms < 1 ? "" : ms < 950 ? ms + " ms" : (ms / 1000).toFixed(1) + " s";
const WORD = { approved: "Approved", pending: "Pending", rejected: "Rejected", failed: "Not processed", running: "In progress", queued: "Queued" }, BUSY = ["queued", "running"];
const main = $("#main"); let timer, view = 0;  // view changes on every navigation, so late answers for an old page are dropped

// ---------- talking to the server
const wire = {
  async call(method, path, body, files) {
    let r, o = { method };
    if (files && Object.keys(files).length) { o.body = new FormData(); o.body.append("body", JSON.stringify(body || {})); for (const k in files) o.body.append(k, files[k]); }
    else if (body) { o.body = JSON.stringify(body); o.headers = { "Content-Type": "application/json" }; }
    try { r = await fetch("/api/" + path, o); } catch { throw new Error("Unable to reach the server. Check your connection and try again."); }
    const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "The request could not be completed. Please try again."); return j;
  },
  image: p => "/api/" + p,
  async file(p, name) { const r = await fetch("/api/" + p); return new File([await r.blob()], name, { type: "application/pdf" }); },
};
const nav = { here: () => location.hash.slice(1), go: p => { if (location.hash === "#" + p) route(); else location.hash = p; }, link: p => `${location.origin}${location.pathname}#${p}` };
const get = p => wire.call("GET", p), post = (p, b, f) => wire.call("POST", p, b, f), go = nav.go;
function toast(t) { const e = $("#toast"); e.textContent = t; e.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove("on"), 4500); }
async function copy(t, ok) { try { await navigator.clipboard.writeText(t); toast(ok); } catch { toast("Copying is blocked by your browser. Select the text to copy it."); } }
const busyButton = async (b, fn) => { b.disabled = true; try { await fn(); } catch (e) { toast(e.message); } finally { b.disabled = false; } };

// One vocabulary everywhere: a pending application is either with the vendor or with us.
const outcome = (status, waiting) => status === "pending" ? (waiting === "vendor" ? ["vendor", "Action required"] : ["us", "Under review"]) : [status, WORD[status]];
const pill = (status, waiting) => { const [c, t] = outcome(status, waiting); return `<span class="pill ${c}">${t}</span>`; };

// ---------- questions, shared by the form, the bank change and the correction page
const HALF = new Set(["country", "entity_type", "trade_name", "reg_number", "started", "website", "city", "postcode", "email", "phone", "bank_other", "bank_branch", "account_number", "bank_code", "sign_name", "sign_role", "staff_name", "staff_relation", "tax_id", "pan"]);
const TYPE = { email: "email", remit_email: "email", phone: "tel" }, AUTO = { legal_name: "organization", contact_name: "name", email: "email", phone: "tel", city: "address-level2", postcode: "postal-code", address: "street-address", website: "url", sign_role: "organization-title" };
const UPPER = new Set(["tax_id", "pan", "bank_code", "udyam", "account_number"]), STAR = `<span class="req" aria-hidden="true">*</span>`;
function question(s, value) {
  const d = document.createElement("div"), id = "q_" + s.key, must = s.need === "must", star = must ? STAR : "", need = must ? 'aria-required="true"' : "", help = s.help ? `<p class="help" id="h_${s.key}">${esc(s.help)}</p>` : "", n = s.choices && Object.keys(s.choices).length, opt = ([k, t]) => `<option value="${k}" ${k === value ? "selected" : ""}>${esc(t)}</option>`; d.className = "q" + (HALF.has(s.key) ? " half" : ""); d.dataset.key = s.key;
  if (s.choices === "tick") d.innerHTML = `<label class="tick"><input type="checkbox" name="${s.key}" ${need} ${value === "yes" ? "checked" : ""}><span>${esc(s.label)}${star}</span></label>`;
  else if (s.choices && n <= 3) d.innerHTML = `<span class="label" id="l_${s.key}">${esc(s.label)}${star}</span>${help}<div class="pick" role="radiogroup" ${need} aria-labelledby="l_${s.key}">${Object.entries(s.choices).map(([k, t]) => `<label><input type="radio" name="${s.key}" value="${k}" ${k === value ? "checked" : ""}>${esc(t)}</label>`).join("")}</div>`;
  else if (s.choices) d.innerHTML = `<label for="${id}"><span>${esc(s.label)}</span>${star}</label>${help}<select id="${id}" name="${s.key}" ${need}><option value="">Select</option>${s.groups ? s.groups.map(([g, xs]) => `<optgroup label="${esc(g)}">${xs.map(opt).join("")}</optgroup>`).join("") : Object.entries(s.choices).map(opt).join("")}</select>`;
  else d.innerHTML = `<label for="${id}"><span>${esc(s.label)}</span>${star}</label>${help}<input id="${id}" name="${s.key}" ${need} type="${TYPE[s.key] || "text"}" ${s.key === "started" || s.key === "postcode" && s.example ? 'inputmode="numeric"' : ""} placeholder="${esc(s.example)}" value="${esc(value)}" maxlength="250" autocomplete="${AUTO[s.key] || "off"}" ${UPPER.has(s.key) ? 'autocapitalize="characters" spellcheck="false"' : ""} ${s.help ? `aria-describedby="h_${s.key}"` : ""}>`;
  if (s.suggest) { const i = $("input", d); i.setAttribute("list", "banknames"); if (!$("#banknames")) get("banks").then(b => { const l = document.createElement("datalist"); l.id = "banknames"; l.innerHTML = b.names.map(x => `<option value="${esc(x)}">`).join(""); document.body.append(l); }).catch(() => {}); }
  if (UPPER.has(s.key)) { const i = $("input", d); i.addEventListener("input", () => { const at = i.selectionStart, v = i.value.toUpperCase(); if (v !== i.value) { i.value = v; i.setSelectionRange(at, at); } }); }
  return d;
}
function say(q, kind, text) { let m = $(".msg", q); const i = $("input,select", q); if (!text) { m?.remove(); i.removeAttribute("aria-invalid"); return; } if (!m) { m = document.createElement("p"); q.append(m); } m.className = "msg " + kind; if (m.textContent !== text) m.textContent = text; kind === "bad" ? i.setAttribute("aria-invalid", "true") : i.removeAttribute("aria-invalid"); }

/* Document list. Each file is recognised as soon as it is attached, and a batch dropped together is sorted into place.
   held: {slot: File}, notes: {slot: {kind, text}}. */
const accepts = f => /pdf|jpeg|png/.test(f.type) || /\.(pdf|jpe?g|png)$/i.test(f.name);
class Papers {
  constructor(root, held, changed) { Object.assign(this, { root, held, changed, notes: {}, list: [], busy: 0 }); }
  draw(list = this.list) {
    this.list = list; const { held, notes } = this;
    this.root.innerHTML = (list.length > 1 ? `<label class="drop"><b>Attach all documents together</b><span>Drop your files here or browse. Each one is placed under the correct heading.</span><input type="file" multiple accept="application/pdf,image/jpeg,image/png,.pdf"></label>` : "") + list.map(d => { const f = held[d.slot], n = notes[d.slot]; return `<label class="paper ${f ? "has" : ""}" data-slot="${d.slot}"><b>${esc(cap(d.label))}${d.need === "must" ? STAR : ""}</b><em>${f ? "Replace" : "Browse"}</em><span>${f ? esc(f.name) : esc(d.help)}</span>${f || !d.why ? "" : `<span>${esc(d.why)}</span>`}${n ? `<i class="msg ${n.kind}">${esc(n.text)}</i>` : ""}<input type="file" ${d.need === "must" ? 'aria-required="true"' : ""} accept="application/pdf,image/jpeg,image/png,.pdf" aria-label="${esc(cap(d.label))}"></label>`; }).join("");
    $$("label.paper, label.drop", this.root).forEach(l => { const take = fs => l.dataset.slot ? this.put(l.dataset.slot, fs[0]) : this.sort([...fs]);
      $("input", l).onchange = e => e.target.files.length && take(e.target.files); l.ondragover = e => { e.preventDefault(); l.classList.add("over"); }; l.ondragleave = () => l.classList.remove("over"); l.ondrop = e => { e.preventDefault(); l.classList.remove("over"); e.dataTransfer.files.length && take(e.dataTransfer.files); }; });
  }
  ok(f) { if (!accepts(f)) { toast(`${f.name}: only PDF, JPG and PNG files are accepted.`); return false; } if (f.size > 10485760) { toast(`${f.name} exceeds the 10 MB limit.`); return false; } return true; }
  async look(f) { try { return await post("identify", {}, { extra: f }); } catch { return {}; } }
  judge(slot, r) { const d = this.list.find(x => x.slot === slot); this.notes[slot] = r.problem ? { kind: "bad", text: r.problem } : r.slot === slot || !("slot" in r) || slot === "extra" ? { kind: "good", text: "Document recognised" } : r.slot ? { kind: "warn", text: `This appears to be a ${r.label}. Please check that the correct file is attached.` } : { kind: "warn", text: `This could not be recognised as a ${d?.label || "valid document"}. Please check that the correct file is attached.` }; if (!("slot" in r)) delete this.notes[slot]; }
  share(slot, f, r) { const got = []; for (const t of r.also || []) if (t !== slot && !this.held[t] && this.list.some(d => d.slot === t)) { this.held[t] = f; this.notes[t] = { kind: "good", text: "Found in the same file" }; got.push(t); } if ((r.also || []).includes(slot)) this.notes[slot] = { kind: "good", text: "Document recognised" }; if (got.length) this.changed?.(); }
  async put(slot, f) { if (!f || !this.ok(f)) return; this.held[slot] = f; this.notes[slot] = { kind: "wait", text: "Checking document" }; this.draw(); $(`[data-slot=${slot}] input`, this.root)?.focus(); this.changed?.(); const r = await this.look(f); if (this.held[slot] !== f) return; this.judge(slot, r); this.share(slot, f, r); if (this.root.isConnected) this.draw(); }
  async sort(files) {
    files = files.filter(f => this.ok(f)); const left = [];
    for (const [i, f] of files.entries()) { const s = $(".drop span", this.root); if (s) s.textContent = `Checking file ${i + 1} of ${files.length}`; const r = await this.look(f), want = this.list.some(d => d.slot === r.slot); if (want) { this.held[r.slot] = f; this.judge(r.slot, r); this.share(r.slot, f, r); } else left.push(f.name); }
    this.draw(); this.changed?.(); if (left.length) toast(`Please attach ${left.length === 1 ? "this file" : "these files"} under the correct heading: ${left.join(", ")}`);
  }
}
const readAnswers = root => Object.fromEntries($$("[name]", root).filter(i => i.type !== "radio" || i.checked).map(i => [i.name, i.type === "checkbox" ? (i.checked ? "yes" : "") : i.value.trim()]));

/* Shows exactly the questions that apply, under their section headings. The server says which, so the form and the
   checks cannot disagree. Existing inputs stay in place when the list changes, so nobody loses their cursor. */
class Form {
  constructor(root, form, extra = {}, onPlan) { Object.assign(this, { root, form, extra, onPlan, seen: new Set(), filter: () => true, n: 0 }); root.addEventListener("input", e => { if (!e.target.name) return; this.read(); clearTimeout(this.t); this.t = setTimeout(() => this.plan(), 450); }); root.addEventListener("change", e => { if (!e.target.name) return; this.seen.add(e.target.name); clearTimeout(this.t); this.plan(); }); }
  read() { Object.assign(this.form, readAnswers(this.root)); }
  async plan() { const n = ++this.n; if (this.root.children.length) this.read(); const p = await post("plan", { form: this.form, ...this.extra }); if (n !== this.n) return; this.p = p; this.draw(); this.onPlan?.(p); }
  draw() {
    const list = this.p.fields.filter(this.filter), keep = new Set(list.map(s => s.key)), at = {}; let last = null;
    $$(".q", this.root).forEach(q => keep.has(q.dataset.key) || q.remove());
    for (const s of list) {
      let g = $$(".group", this.root).find(x => x.dataset.name === s.section);
      if (!g) { g = document.createElement("fieldset"); g.className = "group"; g.dataset.name = s.section; g.innerHTML = `<legend>${esc(s.section)}</legend><div class="qs"></div>`; last ? last.after(g) : this.root.prepend(g); }
      last = g; const box = $(".qs", g); let q = $(`[data-key=${s.key}]`, box);
      if (!q) { q = question(s, this.form[s.key] ?? ""); at[s.section] ? at[s.section].after(q) : box.prepend(q); } else if (!s.choices) { const l = $("label span", q); if (l.textContent !== s.label) l.textContent = s.label; $("input", q).placeholder = s.example; }
      at[s.section] = q; this.tell(s, q);
    }
    $$(".group", this.root).forEach(g => $(".q", g) || g.remove());
    this.offer("account_holder", this.p.name && this.form.account_holder !== this.p.name ? this.p.name : null, "Use legal name"); this.offer("pan", this.p.suggest_pan, "Use PAN from GSTIN: " + this.p.suggest_pan);
  }
  offer(key, value, text) { const q = $(`[data-key=${key}]`, this.root); if (!q) return; $(".fill", q)?.remove(); if (!value) return; const b = document.createElement("button"); b.type = "button"; b.className = "link fill small"; b.textContent = text; b.onclick = () => { $("input", q).value = value; this.seen.add(key); this.plan(); }; $("input", q).after(b); }
  blank(s) { return s.need === "must" && !this.form[s.key]; }
  tell(s, q) { const on = this.seen.has(s.key) || !!this.form[s.key] && !q.contains(document.activeElement), bad = on && (s.problem || (this.blank(s) ? s.choices === "tick" ? "Please confirm to continue." : "This field is required." : "")); say(q, bad ? "bad" : on && s.warning ? "warn" : "good", bad || (on && s.warning) || (this.form[s.key] && !s.problem ? this.p.notes[s.key] : "")); }
  async ready() { clearTimeout(this.t); await this.plan(); const list = this.p.fields.filter(this.filter); list.forEach(s => this.seen.add(s.key)); this.draw(); const bad = list.find(s => s.problem || this.blank(s)); if (bad) { const i = $(`[data-key=${bad.key}] :is(input,select)`, this.root); i.focus(); i.closest(".q").scrollIntoView({ block: "center" }); } return !bad; }
}
const LEGEND = `<p class="legend">${STAR} Required</p>`;

// ---------- vendor: registration
const DRAFT = "countersign-draft"; let prefill = null;
const saved = { get() { try { return JSON.parse(sessionStorage.getItem(DRAFT)) || {}; } catch { return {}; } }, set(v) { try { sessionStorage.setItem(DRAFT, JSON.stringify(v)); } catch {} }, clear() { try { sessionStorage.removeItem(DRAFT); } catch {} } };
async function apply(v, token) {
  const s = await get("invite/" + token); if (v !== view) return; portal(s.buyer, "Vendor registration", s.contact);
  const draft = prefill?.form ? {} : saved.get(), form = prefill?.form || draft.form || {}, held = prefill?.files || {}, sample = prefill?.key || draft.sample; prefill = null; form.country ||= "IN";
  const ids = Object.keys(s.steps); let at = Math.min(draft.at || 0, ids.length - 1), reached = Math.max(at, draft.reached || 0, sample && !draft.form ? ids.length - 1 : 0), before = null;
  const INTRO = { business: "Details of the business that will invoice us.", contact: "The person responsible for this application.", tax: "Enter the numbers as shown on your certificates.", bank: "The account must be in the legal name of your business.", papers: "PDF, JPG or PNG, up to 10 MB each. All pages must be complete and legible.", confirm: "Review your details, then complete the declarations and submit." };
  main.innerHTML = `<ol class="trail"></ol><div class="wizard"><form class="sheet" id="wiz" novalidate><div class="head"><h1></h1>${LEGEND}</div><p class="soft" id="intro"></p><div id="recap"></div><div id="qs"></div><div id="pp"></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps"><button type="button" id="back">Back</button><button class="primary" id="next"></button></div></form><aside class="aside"><h2>Documents required</h2><ul class="need"></ul><p class="small"><a href="#/policy" target="_blank">Vendor Onboarding Policy</a></p></aside></div>`;
  const store = () => saved.set({ form, at, reached, sample });
  const side = p => { const now = p.documents.filter(d => d.need === "must"); $(".need").innerHTML = now.map(d => `<li class="${held[d.slot] ? "has" : ""} ${before && !before.has(d.slot) ? "new" : ""}"><b>${esc(cap(d.label))}</b><span class="soft">${esc(d.help)}</span></li>`).join(""); before = new Set(now.map(d => d.slot)); };
  const P = new Papers($("#pp"), held, () => side(F.p));
  const F = new Form($("#qs"), form, {}, p => { side(p); store(); if (ids[at] === "papers") P.draw(p.documents); if (ids[at] === "confirm") recap(p); });
  const recap = p => { const row = q => `<div><dt>${esc(q.label)}</dt><dd>${esc(q.choices ? q.choices[form[q.key]] : form[q.key])}</dd></div>`; $("#recap").innerHTML = ids.slice(0, 5).map((k, i) => `<section class="recap"><div class="row"><h2>${esc(s.steps[k])}</h2><button type="button" class="link" data-to="${i}" aria-label="Edit ${esc(s.steps[k])}">Edit</button></div><dl>${k === "papers" ? p.documents.filter(d => held[d.slot]).map(d => `<div><dt>${esc(cap(d.label))}</dt><dd>${esc(held[d.slot].name)}</dd></div>`).join("") || "<div><dt>No documents attached</dt></div>" : p.fields.filter(q => q.step === k && form[q.key]).map(row).join("")}</dl></section>`).join(""); $$("[data-to]").forEach(b => b.onclick = () => show(+b.dataset.to)); };
  const missing = () => F.p.documents.filter(d => d.need === "must" && !held[d.slot]), lack = () => { missing().forEach(d => $(`[data-slot=${d.slot}]`).classList.add("gone")); $(".gone")?.scrollIntoView({ block: "center" }); };
  const show = async i => { at = i; reached = Math.max(reached, i); const k = ids[i]; F.filter = q => q.step === k; if (k === "bank") form.bank_country ||= form.country; if (k === "confirm" && !form.sign_name) form.sign_name = form.contact_name || "";
    $("#qs").innerHTML = ""; $("#pp").innerHTML = ""; $("#recap").innerHTML = ""; $("#ferr").hidden = true; $("#wiz h1").textContent = s.steps[k]; $("#intro").textContent = INTRO[k]; $("#back").hidden = !i; $("#next").textContent = k === "confirm" ? "Submit application" : "Continue";
    $(".trail").innerHTML = ids.map((x, n) => `<li class="${n < reached && n !== at ? "done" : ""}"><button type="button" ${n === at ? 'aria-current="step"' : ""} ${n > reached ? "disabled" : ""}><i>${n + 1}</i><span>${esc(s.steps[x])}</span></button></li>`).join(""); $$(".trail button").forEach((b, n) => b.onclick = () => { F.read(); show(n); });
    await F.plan(); scrollTo({ top: 0 }); };
  const stop = t => { $("#ferr").textContent = t; $("#ferr").hidden = false; };
  $("#back").onclick = () => { F.read(); show(at - 1).catch(e => stop(e.message)); };
  $("#wiz").onsubmit = async e => { e.preventDefault(); const b = $("#next"); b.disabled = true; $("#ferr").hidden = true;
    try { if (!await F.ready()) return;
      if (ids[at] === "papers" && missing().length) { lack(); return stop(`Please attach: ${missing().map(d => d.label).join(", ")}.`); }
      if (at < ids.length - 1) return await show(at + 1);
      const early = F.p.fields.find(q => q.step !== "confirm" && (q.problem || F.blank(q))); if (early) { await show(ids.indexOf(early.step)); await F.ready(); return; }
      if (missing().length) { await show(ids.indexOf("papers")); lack(); return stop("Your answers were restored, but attached files are cleared when the page is reloaded. Please attach them again."); }
      const need = new Set(F.p.documents.map(d => d.slot)); b.textContent = "Submitting"; const r = await post("submissions", { form, sample, invite: token }, Object.fromEntries(Object.entries(held).filter(([k]) => need.has(k)))); saved.clear(); go("/track/" + r.token);
    } catch (x) { stop(x.message); b.textContent = ids[at] === "confirm" ? "Submit application" : "Continue"; } finally { b.disabled = false; } };
  await show(at);
}

// ---------- vendor: change of bank account
async function change(v, id) {
  const [x, y] = await Promise.all([get("vendors/" + id), get("policy")]); if (v !== view) return; portal(y.buyer_name, "Bank account change", y.contact_email);
  const held = {}, form = { country: x.country, bank_country: "IN" };
  main.innerHTML = `<div class="track"><h1>Bank account change</h1><p class="lede">${esc(x.legal_name)}, vendor ${esc(x.vendor_id)}. Payments continue to the account ending ${esc(x.account_number.slice(-4))} until this change is confirmed by phone on ${esc(x.phone)}.</p><form class="panel" id="chg" novalidate>${LEGEND}<div id="qs"></div><div id="pp"></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps"><button class="primary">Submit request</button></div></form></div>`;
  const P = new Papers($("#pp"), held), F = new Form($("#qs"), form, { kind: "bank_change", vendor: id }, p => P.draw(p.documents)); await F.plan(); if (v !== view) return;
  $("#chg").onsubmit = async e => { e.preventDefault(); const er = $("#ferr"); er.hidden = true; const b = $("#chg .primary"); b.disabled = true;
    try { if (!await F.ready()) return; const gone = F.p.documents.filter(d => d.need === "must" && !held[d.slot]); if (gone.length) throw new Error(`Please attach: ${gone.map(d => d.label).join(", ")}.`); go("/track/" + (await post(`vendors/${id}/bank`, { form }, held)).token); } catch (z) { er.textContent = z.message; er.hidden = false; } finally { b.disabled = false; } };
}

// ---------- vendor: application status. The same link collects anything that is missing.
async function track(v, token) {
  const q = await get("track/" + token); if (v !== view) return; const chg = q.kind === "bank_change"; portal(q.buyer, chg ? "Bank account change" : "Vendor registration", q.contact_email);
  const n = q.asks.length, thing = chg ? "bank account change" : "application", mail = `<a href="mailto:${esc(q.contact_email)}">${esc(q.contact_email)}</a>`;
  const [cls, status, title, text] = { checking: ["running", "In progress", `Your ${thing} is being checked`, "This usually takes less than a minute. You may close this page and return using the same link."], asked: ["vendor", "Action required", n === 1 ? "One item needs your attention" : `${n} items need your attention`, "Please provide the information below. The rest of your application has been saved."],
    review: ["us", "Under review", `Your ${thing} is under review`, `Our team will respond by email within ${q.review_days} working days. No action is needed from you. ` + (chg ? "Payments will continue to your existing account until the review is complete." : "Please do not begin work or dispatch goods until your registration is approved.")],
    approved: ["approved", "Approved", chg ? "Your bank account has been updated" : "Your registration is approved", chg ? `Payments will be made to the account ending ${esc(q.account)}.` : `You can now receive purchase orders from ${esc(q.buyer)}. Payments will be made to the account ending ${esc(q.account)}.`],
    again: ["rejected", "Not approved", "Your application could not be processed", q.message.map(esc).join("</p><p class='lede'>")], declined: ["rejected", "Not approved", `Your ${thing} was not approved`, `If you have questions about this decision, contact ${mail}.`] }[q.state];
  const mid = { checking: ["busy", "Verification", "In progress"], asked: ["now", "Verification", "Waiting for your response"], review: ["now", "Verification", "Under review by our team"], approved: ["done", "Verification", "Completed"], again: ["stop", "Verification", "Not completed"], declined: ["stop", "Verification", "Completed"] }[q.state];
  main.innerHTML = `<div class="track"><div class="head"><span class="pill ${cls}">${status}</span><span class="soft small">Reference ${esc(q.ref)}</span></div><h1>${title}</h1><p class="lede">${text}</p>${n ? `<ol class="asks ${n === 1 ? "one" : ""}">${q.asks.map(a => `<li>${esc(a)}</li>`).join("")}</ol><form class="panel" id="fix" novalidate>${LEGEND}<div class="qs" id="qs"></div><div id="pp"></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps"><button class="primary">Submit response</button></div></form>` : ""}
    ${q.state === "again" ? `<p style="margin-top:20px"><a class="button primary" href="#/apply/${esc(q.apply)}">Start a new application</a></p>` : ""}
    <h2 class="progress">Progress</h2><ol class="path"><li class="done"><b>Submitted</b><span>${when(q.sent)}</span></li><li class="${mid[0]}"><b>${mid[1]}</b><span>${mid[2]}</span></li>${["again", "declined"].includes(q.state) ? "" : `<li class="${q.state === "approved" ? "done" : ""}"><b>${chg ? "Account updated" : "Vendor approved"}</b><span>${q.state === "approved" ? when(q.updated) : "Pending"}</span></li>`}</ol></div>`;
  if (q.state === "checking") timer = setTimeout(() => track(v, token).catch(e => toast(e.message)), 1200);
  if (q.state === "review") timer = setTimeout(() => track(v, token).catch(() => {}), 10000);
  if (!n) return;
  const held = {}, qs = $("#qs"); q.fields.forEach(s => qs.append(question(s, s.value))); new Papers($("#pp"), held).draw(q.documents);
  $("#fix").onsubmit = async e => { e.preventDefault(); const b = $("#fix .primary"); b.disabled = true; try { await post("track/" + token, { form: readAnswers(qs) }, held); scrollTo({ top: 0 }); await track(v, token); } catch (x) { $("#ferr").textContent = x.message; $("#ferr").hidden = false; b.disabled = false; } };
}

// ---------- vendor: policy
async function policy(v) {
  const p = await get("policy"); if (v !== view) return; portal(p.buyer_name, "Vendor Onboarding Policy", p.contact_email); const co = esc(p.buyer_name), mail = `<a href="mailto:${esc(p.contact_email)}">${esc(p.contact_email)}</a>`;
  const table = (h, rows) => `<div class="scroll"><table class="list plain"><thead><tr>${h.map(x => `<th scope="col">${x}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map((c, i) => i ? `<td>${c}</td>` : `<th scope="row">${c}</th>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const S = [["Purpose and scope", `<p>This policy sets out the requirements for becoming an approved vendor of ${co}. It applies to every business and individual supplying goods or services to the company.</p><p>Purchase orders are issued and payments are made only to approved vendors.</p>`],
    ["How to apply", `<ol><li>Open the registration link sent by your contact at ${co}.</li><li>Complete all fields marked ${STAR}. The form shows only the questions that apply to your business.</li><li>Attach the documents listed in section 3.</li><li>Submit the application. You will receive a private link to follow its status and respond to requests.</li></ol>`],
    ["Required documents", `${table(["Document", "Accepted format", "Required from"], p.documents.map(d => [esc(cap(d.name)), esc(d.accepted), esc(d.who)]))}<h3>Document standards</h3><ul><li>PDF, JPG or PNG, up to 10 MB and ${p.max_pages} pages per file, without password protection.</li><li>Complete and legible, with all edges of the page visible. Several documents may be combined in one file.</li><li>Valid on the date of submission.</li><li>Proof of account must show the printed name of the account holder, the account number and the IFSC.</li><li>Issued in the legal name of the applicant, and unaltered.</li></ul>`],
    ["Assessment", `<p>Each application is assessed in three stages.</p><ul><li><b>Completeness.</b> All required information and documents are present, valid and in the correct format.</li><li><b>Consistency.</b> Names, tax numbers, addresses and bank details match across the application and every document.</li><li><b>Verification.</b> Details are confirmed with tax authorities, banks, sanctions lists and company records.</li></ul>`],
    ["Outcomes", table(["Status", "Meaning", "Next step"], [["Approved", "All requirements are met.", "You can receive purchase orders."], ["Action required", "Information is missing, incorrect or out of date.", "Respond using your application link. Only the listed items are needed."], ["Under review", "The application is being assessed by our team.", `We respond within ${p.review_days} working days.`], ["Not approved", "The requirements of this policy are not met.", "See section 7."]])],
    ["Common reasons for return", `${table(["Reason", "How to resolve it"], [["Required information missing", "Complete all fields marked *."], ["Document missing, illegible or incorrect", "Attach a clear copy of the document named in the request."], ["Document expired", "Attach the current document. If renewal is in progress, apply once it is issued."], ["GSTIN, PAN or other tax number invalid", "Enter the number exactly as printed on the certificate."], ["GSTIN and PAN belong to different businesses", "Provide both for the business that will issue invoices."], ["Name does not match the document", "Enter the legal name exactly as printed on your tax registration, in English letters."], ["Proof of account shows no name", "Attach a cheque with your name printed on it, a bank letter or the first page of a statement."], ["IFSC does not exist, or belongs to another bank", "Copy the IFSC from your current cheque book or passbook. Codes of merged banks are no longer valid."], ["GSTIN and address in different states", "Provide the GSTIN for the location you will supply from."], ["Bank details do not match the proof of account", "Correct the details, or attach proof for the account entered."], ["Account not recognised by the bank", "Confirm the account number and IFSC with your bank."]])}<p>After ${p.max_rounds} unsuccessful submissions, our team will contact you by phone.</p>`],
    ["When an application is not approved", `<p>An application is not approved where:</p><ul><li>no valid tax identity is provided;</li><li>the tax registration is cancelled, suspended or inactive;</li><li>the business, or an account or registration it uses, is connected to a vendor previously removed by the company;</li><li>the business or its owners are subject to sanctions or debarment;</li><li>information provided is false, misleading or altered.</li></ul><p>In the first two cases you may apply again once the issue is resolved.</p>`],
    ["Bank accounts and payments", `<ul><li>Select your bank from the list. If it is not listed, enter its name and branch. The IFSC must belong to that bank.</li><li>Payments are made only to an account in the legal name of the vendor. An account name that differs, even slightly, is returned for correction and reviewed if the difference remains. Sole proprietors may use an account in their own name or trade name.</li><li>Payment to a finance company or group company requires a signed authorisation letter and is confirmed by phone.</li><li>An account held outside the vendor's country requires an explanation and further review.</li><li>Micro and small enterprises registered under the MSMED Act are paid within the period required by that Act.</li><li>Every change of bank account is confirmed by calling the phone number already on record. Payments continue to the existing account until then.</li></ul>`],
    ["Conflicts of interest", `<p>Applicants must declare any owner or close relative who works for ${co}. A declared relationship does not affect the outcome. The employee concerned takes no part in decisions about the vendor.</p><p>Failure to declare a relationship may result in the application being declined.</p>`],
    ["Use of information", `<p>Information provided is used to assess the application, manage the vendor relationship, make payments and meet legal obligations. It may be shared with tax authorities, banks and verification providers for these purposes.</p>`],
    ["Contact", `<p>Questions about this policy or an application: ${mail}.</p>`]];
  const id = i => "s" + (i + 1);
  main.innerHTML = `<div class="policy"><nav aria-label="Contents"><h2>Contents</h2><ol>${S.map(([t], i) => `<li><button class="link" data-sec="${id(i)}">${t}</button></li>`).join("")}</ol></nav><article><h1>Vendor Onboarding Policy</h1><p class="soft">${co}<br>Version ${esc(p.policy_version)}, effective ${esc(p.policy_effective)}</p>${S.map(([t, h], i) => `<section id="${id(i)}"><h2>${i + 1}. ${t}</h2>${h}</section>`).join("")}</article></div>`;
  $$("[data-sec]").forEach(b => b.onclick = () => $("#" + b.dataset.sec).scrollIntoView({ behavior: "smooth" }));
}

// ---------- procurement: applications
let filter = "all", looking = "";
const seek = (id, value, label) => `<input class="seek" id="${id}" type="search" value="${esc(value)}" placeholder="${label}" aria-label="${label}">`;
function seeking(id, set, draw) { const i = $("#" + id); if (!i) return; i.oninput = () => { const at = i.selectionStart; set(i.value); draw(); const n = $("#" + id); n?.focus(); n?.setSelectionRange(at, at); }; }
const KIND = r => r.status === "pending" ? outcome(r.status, r.waiting_on)[0] : r.status;
async function inbox(v, kept) {
  const got = kept || await get("submissions"), { runs: rows, remind_after_days: days } = got; if (v !== view) return; const focused = document.activeElement?.id === "find", caret = $("#find")?.selectionStart, hit = r => !looking || `${r.name} ${r.ref} ${r.vendor_id || ""} ${r.headline || ""} ${r.owner || ""}`.toLowerCase().includes(looking.toLowerCase());
  const F = [["all", "All"], ["us", "Under review"], ["vendor", "Action required"], ["approved", "Approved"], ["rejected", "Rejected"]], n = k => rows.filter(r => k === "all" || KIND(r) === k).length, show = rows.filter(r => (filter === "all" || KIND(r) === filter) && hit(r));
  const ran = rows.filter(r => r.ms && !BUSY.includes(r.status)), auto = rows.filter(r => r.auto === "approved").length, wait = rows.filter(r => KIND(r) === "us").map(r => r.updated), age = wait.length ? (Date.now() / 1000 - Math.min(...wait)) / 3600 : 0;
  const facts = !ran.length ? "" : `${auto} of ${rows.length} approved without a reviewer. Checks take ${took(Math.round(ran.reduce((t, r) => t + r.ms, 0) / ran.length))} on average.${wait.length ? ` Longest wait for review: ${age < 1 ? "under an hour" : age < 48 ? plural(Math.floor(age), "hour") : plural(Math.floor(age / 24), "day")}.` : ""}`;
  setBadge(n("us"));
  main.innerHTML = `<div class="head"><div><h1>Applications</h1>${facts ? `<p class="lede wide">${facts}</p>` : ""}</div><div class="row"><a class="button" href="/api/export.csv">Export CSV</a><button class="primary" data-invite>Invite vendor</button></div></div>
    <div class="counts" role="group" aria-label="Filter by status">${F.map(([k, t]) => `<button data-f="${k}" class="${k}" aria-pressed="${filter === k}"><b>${n(k)}</b>${t}</button>`).join("")}</div>
    ${rows.length ? `${seek("find", looking, "Search vendor, reference or reason")}<div class="scroll"><table class="list apps"><thead><tr><th>Vendor</th><th>Status</th><th>Reason</th><th>Assigned to</th><th>Received</th></tr></thead><tbody>${show.map(r => `<tr><td><a href="#/check/${r.id}">${esc(r.name || "Unnamed vendor")}</a><small>${esc(r.vendor_id || r.ref)}${r.kind === "bank_change" ? ", bank account change" : ""}</small></td><td>${pill(r.status, r.waiting_on)}</td><td>${esc(r.stage || r.headline || r.error)}${r.status === "approved" && r.conditions.length ? `<small>With ${plural(r.conditions.length, "condition")}</small>` : ""}${r.review ? `<small>Decided by reviewer</small>` : ""}</td><td>${r.status === "pending" ? esc(r.owner) + (r.waiting_on === "vendor" ? `<small>Reminder due ${new Date((r.updated + days * 86400) * 1000).toLocaleDateString([], { day: "numeric", month: "short" })}</small>` : "") : ""}</td><td>${when(r.created)}</td></tr>`).join("") || `<tr><td colspan="5">No applications match.</td></tr>`}</tbody></table></div>` : `<div class="empty"><h2>No applications yet</h2><p>Invite a vendor to register, or run the test vendors.</p><div class="row"><button class="primary" data-invite>Invite vendor</button><a class="button" href="#/tests">Test vendors</a></div></div>`}`;
  $$("[data-f]").forEach(b => b.onclick = () => { filter = b.dataset.f; clearTimeout(timer); inbox(v).then(() => $(`[data-f="${filter}"]`)?.focus()); }); invites(); seeking("find", x => looking = x, () => { clearTimeout(timer); inbox(v, got); }); if (focused && !kept) { $("#find")?.focus(); $("#find")?.setSelectionRange(caret, caret); }
  timer = setTimeout(() => { if (!$("dialog[open]")) return inbox(v).catch(() => {}); }, rows.some(r => BUSY.includes(r.status)) ? 1500 : 8000);
}
function invites() { $$("[data-invite]").forEach(b => b.onclick = () => busyButton(b, async () => { const p = "/apply/" + (await get("invite")).token; $("#invitelink").textContent = nav.link(p); $("#openinvite").href = "#" + p; $("#copyinvite").onclick = () => copy(nav.link(p), "Link copied"); $("#invite").showModal(); })); }

// ---------- procurement: test vendors
let running = false, testFilter = "all", testSeek = "";
async function tests(v, kept) {
  const got = kept || await get("tests"), { groups, cases } = got; if (v !== view) return; const focused = document.activeElement?.id === "findtest", caret = $("#findtest")?.selectionStart, hit = c => !testSeek || `${c.id} ${c.title} ${c.about}`.toLowerCase().includes(testSeek.toLowerCase());
  const done = cases.filter(c => c.last && !c.last.running), ok = done.filter(c => c.last.ok).length, open = cases.filter(c => hit(c) && (testFilter === "all" || (testFilter === "failed" ? c.last && !c.last.running && !c.last.ok : c.group === testFilter)));
  const res = c => !c.last ? `<span class="soft">Not run</span>` : c.last.running ? `<span class="pill running">In progress</span>` : `<a href="#/check/${c.last.id}">${pill(c.last.status || "failed", c.last.waiting)}</a><small class="${c.last.ok ? "okay" : "off"}">${c.last.ok ? "✓ As expected" : "✕ Differs from expected"}</small>`;
  const row = c => `<tr><td class="cid">${c.id}</td><td><b>${esc(c.title)}</b><small>${esc(c.about)}</small></td><td>${pill(c.status, c.waiting)}</td><td>${res(c)}</td><td class="acts"><button data-go="${c.key}" aria-label="Run ${esc(c.title)}">Run</button>${c.form ? `<button data-fill="${c.key}" aria-label="Open form for ${esc(c.title)}">Open form</button>` : ""}</td></tr>`;
  main.innerHTML = `<div class="head"><div><h1>Test vendors</h1><p class="lede">${cases.length} scenarios${done.length ? `. ${done.length} run, ${ok} as expected` : ""}.</p></div><div class="row"><button id="reset">Reset data</button><button class="primary" id="all">Run all</button></div></div>
    <div class="row filters">${[["all", "All"], ...groups.map(g => [g.key, g.title]), ...(ok < done.length ? [["failed", "Differs from expected"]] : [])].map(([k, t]) => `<button data-t="${k}" aria-pressed="${testFilter === k}">${esc(t)} ${k === "all" ? cases.length : k === "failed" ? done.length - ok : cases.filter(c => c.group === k).length}</button>`).join("")}</div>${seek("findtest", testSeek, "Search scenarios")}${open.length ? "" : `<p class="soft">No scenarios match.</p>`}
    ${groups.filter(g => open.some(c => c.group === g.key)).map(g => `<section class="section"><h2>${esc(g.title)}</h2><div class="scroll"><table class="list suite"><thead><tr><th>ID</th><th>Scenario</th><th>Expected</th><th>Result</th><th></th></tr></thead><tbody>${open.filter(c => c.group === g.key).map(row).join("")}</tbody></table></div></section>`).join("")}`;
  seeking("findtest", x => testSeek = x, () => tests(v, got)); if (focused && !kept) { $("#findtest")?.focus(); $("#findtest")?.setSelectionRange(caret, caret); }
  $$("[data-t]").forEach(b => b.onclick = () => { testFilter = b.dataset.t; clearTimeout(timer); tests(v); });
  $$("[data-go]").forEach(b => b.onclick = () => busyButton(b, async () => go("/check/" + (await post("tests/" + b.dataset.go)).id)));
  $$("[data-fill]").forEach(b => b.onclick = () => busyButton(b, async () => { const key = b.dataset.fill, x = await get("tests/" + key), files = {}; for (const f of x.files) files[f] = await wire.file(`tests/${key}/${f}.pdf`, f + ".pdf"); prefill = { form: x.form, files, key }; go("/apply/" + (await get("invite")).token); }));
  $("#reset").onclick = () => $("#ask").showModal();
  const all = $("#all"); if (running) { all.disabled = true; all.textContent = running; }
  all.onclick = async () => { let n = 0; try { for (const c of cases) { running = `Running ${++n} of ${cases.length}`; const b = $("#all"); if (b) { b.disabled = true; b.textContent = running; } await post("tests/" + c.key, { fast: true }); } } catch (e) { toast(e.message); } finally { running = false; if (view === v) tests(v); } };
  if (running || cases.some(c => c.last?.running)) timer = setTimeout(() => { if (!$("dialog[open]")) return tests(v).catch(() => {}); }, 2500);
}

// ---------- procurement: one submission
const WATCH = { tax: { tax_id: ["tax_number", "identity"], legal_name: ["tax_name", "register_name"], status: ["tax_status", "register_status"] }, pan: { pan: ["pan_number", "identity", "entity"], legal_name: ["pan_name"] }, bank: { account_holder: ["holder", "near_name", "bank_holder", "third_party"], account_number: ["bank_account_number", "bank_real_name", "bank_blocked", "bank_no_name", "bank_invalid", "blocked", "shared_account", "staff", "bank_numbers"], bank_code: ["bank_bank_code", "branch", "bank_numbers"] }, msme: { udyam: ["msme"], enterprise_type: ["msme"] }, payee_letter: { payee: ["payee_letter", "third_party"], legal_name: ["paper_name"] } };
const OTHER = { legal_name: ["paper_name"], valid_until: ["expired", "in_date", "expiring"] }, RANK = ["reject", "person", "vendor", "pass"], STAGE_DOC = { identity: "tax", compare: "pan", bank: "bank", known: "bank", outside: "bank" };
const LEAD_DOC = { near_name: "bank", holder_missing: "bank", branch: "bank", outside_off: "tax", blocked: "bank", bank_real_name: "bank", bank_blocked: "bank", bank_no_name: "bank", bank_invalid: "bank", outside_down: "bank", holder: "bank", shared_account: "bank", staff: "bank", bank_country: "bank", bank_change: "bank", third_party: "payee_letter", bank_account_number: "bank", bank_bank_code: "bank", pan_number: "pan", pan_name: "pan", entity: "pan", msme: "msme", expired: "licence", no_gstin: "declaration" };
const all = r => r.stages.flatMap(s => s.checks);
function docView(r, slot, fresh) {
  const d = r.documents[slot]; if (!d) return `<div class="page blank">Loading documents</div>`; if (d.error) return `<div class="page blank">${esc(d.error)}</div>`;
  const w = WATCH[d.values.doc_type] || OTHER, name = r.doc_names[d.values.doc_type]?.toLowerCase();
  const st = f => { const seen = all(r).filter(c => (w[f] || []).includes(c.id) && (c.id !== "blocked" || (c.facts.links || []).includes("bank account")) && (!["paper_name", "expired", "in_date", "expiring"].includes(c.id) || c.title.toLowerCase() === name)).map(c => c.status); return RANK.find(x => seen.includes(x)) || ""; };
  const by = d.reader === "Reviewer" ? "Entered by the reviewer" : /gemini|claude/i.test(d.reader || "") ? "Read by AI" : "Read by the built-in reader", ai = by === "Read by AI";
  return `<p class="by ${ai ? "ai" : ""}">${by}${d.method === "ocr" ? ", from a photograph or scan" : ""}</p>` + d.pages.map((i, at) => `<div class="page"><a href="${wire.image(`submissions/${r.id}/page/${slot}/${i}`)}" target="_blank" title="Open full size"><img loading="lazy" onload="this.classList.add('on')" src="${wire.image(`submissions/${r.id}/page/${slot}/${i}?r=${d.round}`)}" alt="${esc(cap(r.doc_names[slot]))}, page ${i + 1}"></a>${Object.entries(d.boxes).filter(([f, b]) => b.page === i && w[f]).map(([f, b]) => `<span class="box ${st(f)}" style="left:${b.x0 * 100 - .5}%;top:${b.y0 * 100 - .4}%;width:${(b.x1 - b.x0) * 100 + 1}%;height:${(b.y1 - b.y0) * 100 + .8}%"></span>`).join("")}${!at && ["approved", "pending", "rejected"].includes(r.status) ? `<span class="stamp ${r.status} ${fresh ? "fresh" : ""}">${WORD[r.status].toUpperCase()}</span>` : ""}</div>`).join("");
}
function claims(r) {
  if (!r.matrix.length) return ""; const cols = Object.entries({ tax: "Tax document", pan: "PAN document", bank: "Proof of account", outside: "External records" }).filter(([k]) => r.matrix.some(m => m.cells[k]));
  return `<div class="claims"><table><caption>Verification summary</caption><thead><tr><th></th><th>Application</th>${cols.map(([k, n]) => `<th class="${k === "outside" ? "far" : ""}">${n}</th>`).join("")}</tr></thead><tbody>${r.matrix.map(m => `<tr><th scope="row">${esc(m.label)}</th><td>${esc(m.claim) || "Not provided"}</td>${cols.map(([k]) => { const c = m.cells[k]; return c ? `<td class="${c.ok ? "ok" : "no"}">${c.ok ? "Match" : esc(c.value)}</td>` : `<td class="nil"></td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
}
const GLYPH = { skipped: "–", pass: "✓", vendor: "!", person: "!", reject: "✕", failed: "✕" }, TAG = { vendor: "Vendor action", person: "Manual review", reject: "Reject" }, OUT = { pending: "person", rejected: "reject" };
const stage = s => { const st = OUT[s.outcome] || s.status; return `${s.question ? `<li class="ask" role="presentation"><h2>${esc(s.question)}</h2></li>` : ""}<li class="stage ${st}"><span class="dot" aria-hidden="true">${GLYPH[st] || ""}</span><div class="top"><h3>${esc(s.title)}</h3><span class="ms">${s.status === "running" ? "In progress" : took(s.ms)}</span></div>${s.summary ? `<p>${esc(s.summary)}</p>` : ""}${s.checks.length ? `<details ${["pass", "skipped"].includes(s.status) ? "" : "open"}><summary>${plural(s.checks.length, "check")}</summary><ul class="checks">${s.checks.map(c => `<li class="${c.status}"><b>${esc(c.title)}</b>${TAG[c.status] ? `<span class="tag">${TAG[c.status]}</span>` : ""}<br>${esc(c.detail)}</li>`).join("")}</ul></details>` : ""}</li>`; };
function verdict(r) {
  const d = r.decision, rv = r.review;
  if (r.status === "failed") return `<section class="verdict failed"><h2>Processing stopped</h2><p>${esc(r.error)}</p></section>`;
  if (!d) return `<section class="verdict"><h2>${r.status === "queued" ? "Queued" : "Verification in progress"}</h2><p>${esc(r.stages.find(s => s.status === "running")?.title || "Starting")}</p></section>`;
  const asked = r.asked && r.status === "pending";
  return `<section class="verdict ${r.status}"><strong>${outcome(r.status, d.waiting_on)[1]}${rv ? " by reviewer" : ""}${r.vendor_id && r.kind === "new" ? ", vendor " + esc(r.vendor_id) : ""}</strong><h2>${esc(d.headline)}</h2><p>${esc(d.reason)}</p><dl>${rv ? `<dt>Reason</dt><dd>${esc(rv.reason)}</dd>` : asked ? `<dt>Requested</dt><dd>${esc(r.asked.text)}</dd><dt>Next step</dt><dd>Awaiting the vendor's reply.</dd>` : `<dt>Next step</dt><dd>${esc(d.action)}</dd><dt>Assigned to</dt><dd>${esc(d.owner)}</dd>`}${d.conditions.map(t => `<dt>${r.status === "approved" ? "Condition" : "If approved"}</dt><dd>${esc(t)}</dd>`).join("")}</dl>
    ${d.other_issues.length ? `<details open><summary>${plural(d.other_issues.length, "further issue")}</summary><ul>${d.other_issues.map(o => `<li>${esc(o)}</li>`).join("")}</ul></details>` : ""}${d.held_back.length && !asked && !rv ? `<p style="margin-top:10px">${plural(d.held_back.length, "vendor request")} on hold until the review is complete.</p>` : ""}</section>`;
}
const letter = (m, link) => `<div class="note"><b>To:</b> ${esc(m.to)}\n<b>Subject:</b> ${esc(m.subject)}\n\n${esc(m.body.replace("[link]", link))}</div>`;
function after(r) {
  if (r.status === "failed") return { rest: "", act: `<section class="panel"><h2>Repeat checks</h2><p class="soft">Nothing was lost. The vendor sees that the application is under review.</p><p style="margin-top:12px"><button class="primary" id="recheck">Repeat checks</button></p></section>` };
  if (!r.decision) return { act: "", rest: "" };
  const d = r.decision, m = d.message, link = nav.link("/track/" + r.token), wait = r.status === "pending" && d.waiting_on === "vendor", stuck = all(r).some(c => c.status === "vendor") || d.lead === "existing";
  const own = `<section class="panel"><h2>Vendor link</h2><p class="soft">${wait ? "The vendor uses this link to respond to the request." : "The vendor uses this link to follow the status of the application."}</p><div class="linkbox"><code>${esc(link)}</code></div><div class="row"><a class="button ${wait ? "primary" : ""}" href="#/track/${r.token}" target="_blank">Open vendor page</a><button id="copylink">Copy link</button></div></section>`;
  const settle = r.status === "pending" ? `<section class="panel"><h2>Reviewer decision</h2><form id="review"><div class="pick" role="radiogroup" aria-label="Decision">${stuck ? "" : `<label><input type="radio" name="action" value="approve">Approve</label>`}${wait ? "" : `<label><input type="radio" name="action" value="ask">Request information</label>`}<label><input type="radio" name="action" value="reject">Reject</label></div><div id="how" hidden><p style="margin-top:14px"><label for="why" id="whyl" style="font-weight:650"></label></p><textarea id="why" maxlength="500"></textarea><div id="tdoc" hidden>${r.ask_account ? `<label class="tick"><input type="checkbox" id="wantacct"><span>Allow a different bank account, with proof</span></label>` : ""}<label class="tick"><input type="checkbox" id="wantdoc"><span>Allow a supporting document</span></label></div>${r.needs_call ? `<label class="tick" id="tcall" hidden><input type="checkbox" id="called"><span>${r.kind === "bank_change" ? "Confirmed by phone on the number already on record" : "Verified using independently sourced details"}</span></label>` : ""}<p class="err" id="rerr" role="alert" hidden></p><p style="margin-top:14px"><button class="primary" id="settle"></button></p></div></form></section>` : "";
  const why = `<p style="margin-top:12px"><label style="font-weight:650">Reason<input name="reason" maxlength="300" required></label></p><p class="err" role="alert" hidden></p>`;
  const byHand = r.readable.length || r.acceptable.length ? `<section class="panel"><h2>Resolve without the vendor</h2>${r.readable.map(x => `<details class="fixer"><summary>Enter the ${esc(x.name)} by hand</summary><form data-read="${x.slot}"><p class="soft small">Copy the values from the page shown. All checks run again.</p>${x.fields.map(k => `<p><label>${esc(r.labels[k] || k)}<input name="${k}" required autocomplete="off"></label></p>`).join("")}${why}<button>Save and repeat checks</button></form></details>`).join("")}${r.acceptable.map((x, i) => `<details class="fixer"><summary>Accept: ${esc(x.title.toLowerCase())}</summary><form data-accept="${i}"><p class="soft small">${esc(x.detail)}</p>${why}<button>Accept and repeat checks</button></form></details>`).join("")}</section>` : "";
  const tc = r.case ? `<section class="panel case"><h2>Test case ${esc(r.case.id)}</h2><p>${esc(r.case.title)}. ${esc(r.case.about)}.</p><p class="${r.case.ok ? "okay" : "off"}">${r.case.ok ? "✓ Result as expected" : "✕ Result differs from expected"}</p>${r.has_reply ? `<p style="margin-top:12px"><button id="reply">Send prepared vendor reply</button></p>` : ""}</section>` : "";
  const again = r.can_recheck ? `<section class="panel"><h2>Repeat verification</h2><p class="soft">Runs all checks again with the information already received.</p><p style="margin-top:12px"><button class="primary" id="recheck">Repeat checks</button></p></section>` : "";
  const mails = [m && !r.review && !r.asked ? [m.to.includes("internal") ? "Internal notification" : "Email to vendor", letter(m, link), "copy"] : 0, d.vendor_note && !r.review && !r.asked ? ["Email to vendor", letter(d.vendor_note, link), "copynote"] : 0].filter(Boolean);
  return { act: again + (wait ? own + byHand + settle : byHand + settle) + tc, rest: `${mails.length ? `<section class="panel"><h2>Messages</h2><p class="soft">Drafts</p>${mails.map(([t, h, id]) => `<details class="fixer"><summary>${t}</summary>${h}<button id="${id}">Copy message</button></details>`).join("")}</section>` : ""}
    ${wait ? "" : own}
    <section class="panel"><details><summary>Application details</summary><table class="fields">${r.answers.map(a => `<tr><th scope="row">${esc(a.label)}</th><td>${esc(a.value)}</td></tr>`).join("")}</table></details></section>
    <section class="panel"><h2>Activity log</h2>${r.rounds.length ? `<p class="soft">${r.rounds.map(x => `Submission ${x.round}: ${esc(x.headline)}.`).join(" ")} Current submission: ${r.round}.</p>` : ""}<ul class="log">${r.log.map(l => `<li><span class="soft">${clock(l.at)}</span><span>${esc(l.text)}</span></li>`).join("")}</ul><p style="margin-top:12px"><button id="json">Export record</button></p></section>` };
}
async function check(v, id) {
  let last = "", live = false, tab = "tax", picked = false;
  const tick = async () => {
    const r = await get("submissions/" + id); if (v !== view) return; const busy = BUSY.includes(r.status), sig = JSON.stringify([r.status, r.round, r.stages.map(s => s.status), r.log.length]);
    if (sig !== last) {
      if (!last) main.innerHTML = `<div class="head"><h1>${esc(r.form.legal_name || "Unnamed vendor")}${r.kind === "bank_change" ? ": bank account change" : ""}</h1><span class="soft">${esc(r.ref)}<br>${when(r.created)}</span></div><div class="run"><div class="left"><div class="tabs" role="tablist" aria-label="Documents" id="tabs"></div><div class="docwrap" id="doc"></div><div id="rest"></div></div><div class="side"><div id="verdict" aria-live="polite"></div><div id="matrix"></div><div id="after"></div><ol class="stages" id="stages"></ol></div></div>`;
      last = sig; const slots = Object.keys(r.doc_names).filter(k => r.documents[k]);
      if (!picked) tab = busy ? STAGE_DOC[r.stages.find(s => s.status === "running")?.id] || tab : LEAD_DOC[r.decision?.lead] || [...(r.decision?.asks || []), ...(r.decision?.held_back || [])].flatMap(a => a.docs)[0] || (r.decision?.status === "approved" ? "bank" : "tax");
      if (slots.length && !r.documents[tab]) tab = slots[0];
      const draw = fresh => { $("#tabs").innerHTML = slots.map(s => `<button role="tab" aria-selected="${s === tab}" data-tab="${s}" class="${r.documents[s].error || (r.filed && !Object.values(r.filed).includes(s)) ? "bad" : ""}">${esc(r.doc_names[s])}</button>`).join(""); $("#doc").innerHTML = !slots.length && !busy ? `<div class="page blank">No documents received</div>` : docView(r, tab, fresh); $$("[data-tab]").forEach(b => b.onclick = () => { tab = b.dataset.tab; picked = true; draw(false); $(`[data-tab=${tab}]`).focus(); }); };
      draw(live && !busy); $("#verdict").innerHTML = verdict(r); $("#matrix").innerHTML = claims(r); $("#stages").innerHTML = r.stages.map(stage).join(""); { const x = after(r); $("#after").innerHTML = x.act; $("#rest").innerHTML = x.rest; $(".run").classList.toggle("busy", busy); } actions(r, tick); if (!busy) badge();
    }
    if (busy) { live = true; timer = setTimeout(() => tick().catch(retry), 220); }
  };
  const retry = e => { if (v !== view) return; toast(e.message); timer = setTimeout(() => tick().catch(retry), 2000); };
  await tick();
}
function actions(r, tick) {
  const link = nav.link("/track/" + r.token), on = (s, fn) => { const e = $(s); if (e) e.onclick = () => busyButton(e, fn); }, text = n => `To: ${n.to}\nSubject: ${n.subject}\n\n${n.body.replace("[link]", link)}`;
  on("#copy", () => copy(text(r.decision.message), "Message copied")); on("#copynote", () => copy(text(r.decision.vendor_note), "Message copied")); on("#copylink", () => copy(link, "Link copied"));
  on("#reply", async () => { await post(`submissions/${r.id}/reply`); scrollTo({ top: 0 }); await tick(); });
  on("#recheck", async () => { await post(`submissions/${r.id}/recheck`); scrollTo({ top: 0 }); await tick(); });
  on("#json", () => { const { ws, token, ...rec } = r, a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(rec, null, 2)], { type: "application/json" })); a.download = `decision-${r.id}.json`; a.click(); URL.revokeObjectURL(a.href); });
  $$("[data-read],[data-accept]").forEach(f => { const slot = f.dataset.read; if (slot) f.closest("details").ontoggle = e => { if (e.target.open) $(`[data-tab="${slot}"]`)?.click(); };
    f.onsubmit = async e => { e.preventDefault(); const b = $("button", f), er = $(".err", f), v = Object.fromEntries(new FormData(f)), x = r.acceptable[f.dataset.accept]; b.disabled = true; er.hidden = true; try { await (slot ? post(`submissions/${r.id}/read`, { slot, values: v, reason: v.reason }) : post(`submissions/${r.id}/accept`, { check: x.check, detail: x.detail, reason: v.reason })); scrollTo({ top: 0 }); await tick(); } catch (x) { er.textContent = x.message; er.hidden = false; b.disabled = false; } }; });
  const f = $("#review"); if (!f) return; let act;
  const L = { approve: ["Reason for approval", "Approve", "Approved"], ask: ["Request to the vendor", "Send request", "Request added to the vendor's page"], reject: ["Reason for rejection", "Reject", "Rejected"] };
  $$("[name=action]", f).forEach(i => i.onchange = () => { act = i.value; $("#how").hidden = false; $("#whyl").textContent = L[act][0]; $("#settle").textContent = L[act][1]; $("#tdoc").hidden = act !== "ask"; if ($("#tcall")) $("#tcall").hidden = act !== "approve"; $("#rerr").hidden = true; });
  f.onsubmit = async e => { e.preventDefault(); const er = $("#rerr"), b = $("#settle"); er.hidden = true; b.disabled = true; try { await post(`submissions/${r.id}/review`, { action: act, reason: $("#why").value, confirmed: !!$("#called")?.checked, document: $("#wantdoc").checked, account: !!$("#wantacct")?.checked }); toast(L[act][2]); await tick(); scrollTo({ top: 0 }); } catch (x) { er.textContent = x.message; er.hidden = false; b.disabled = false; } };
}

// ---------- procurement: vendors, integrations
async function vendors(v) {
  const { vendors: x } = await get("vendors"); if (v !== view) return;
  main.innerHTML = `<div class="head"><h1>Vendors</h1><button class="primary" data-invite>Invite vendor</button></div><div class="scroll" style="margin-top:22px"><table class="list"><thead><tr><th>Vendor</th><th>Status</th><th>Tax number</th><th>Bank account</th><th>Phone</th><th></th></tr></thead><tbody>${x.map(r => `<tr><td>${esc(r.legal_name)}<small>${esc(r.vendor_id)}</small></td><td><span class="pill ${r.status === "blocked" ? "rejected" : "approved"}">${r.status === "blocked" ? "Blocked" : "Active"}</span>${r.note ? `<small>${esc(r.note)}</small>` : ""}</td><td>${esc(r.tax_id || r.pan)}</td><td>Ending ${esc(r.account_number.slice(-4))}${r.history.length ? `<small>Previously ${r.history.map(h => esc(h.account_number.slice(-4))).join(", ")}</small>` : ""}</td><td>${esc(r.phone)}</td><td>${r.status === "blocked" ? "" : `<a href="#/change/${r.vendor_id}" target="_blank">Change bank account</a>`}${r.run_id ? `<small><a href="#/check/${r.run_id}">View application</a></small>` : ""}</td></tr>`).join("")}</tbody></table></div>`; invites();
}
async function connections(v) {
  const c = await get("connections"); if (v !== view) return; const st = (on, t) => `<p class="state ${on ? "on" : "off"}">${t}</p>`;
  const field = (n, l, val) => `<div class="q"><label for="${n}">${l}</label><input id="${n}" value="${esc(val)}" maxlength="80"></div>`, tool = (what, inner, label) => `<form data-try="${what}">${inner}<p style="margin-top:14px"><button>${label}</button></p><div aria-live="polite"></div></form>`;
  main.innerHTML = `<h1>Integrations</h1><div class="links">
    <section class="panel"><h2>EU VAT register (VIES)</h2>${st(true, "Connected")}<p class="soft small">Germany, France, Netherlands and Ireland</p>${tool("eu", field("eu_a", "VAT number", "IE6388047V"), "Look up")}</section>
    <section class="panel"><h2>Sanctions screening</h2>${st(c.sanctions.on, c.sanctions.on ? `Connected, ${c.sanctions.count.toLocaleString()} names` : "Unavailable")}<p class="soft small">US Consolidated Screening List, updated daily</p>${tool("sanctions", field("sanctions_a", "Person or company", "Brindle Packaging Pvt Ltd"), "Search")}</section>
    <section class="panel"><h2>GST register and bank account verification</h2>${st(c.india.on, c.india.on ? `Connected${c.india.test ? ", test mode" : ""}` : "Not connected")}<p class="soft small">Cashfree Secure ID</p>${c.india.on && c.india.test ? tool("gstin", field("gstin_a", "GSTIN", "29AAICP2912R1ZR"), "Look up") + tool("bank", field("bank_a", "Account number", "026291800001191") + field("bank_b", "IFSC", "YESB0000262"), "Look up") : ""}</section>
    <section class="panel"><h2>Indian bank branches</h2>${st(true, `${c.branches.toLocaleString()} branches`)}<p class="soft small">RBI branch list</p>${tool("ifsc", field("ifsc_a", "IFSC", "HDFC0001102"), "Look up")}</section>
    <section class="panel"><h2>Document reader</h2>${st(true, c.reader.on ? `Connected to ${esc(c.reader.name)}` : "Built-in reader")}<p class="soft small">PDF, scans and photographs</p><h2 style="margin-top:22px">Storage</h2><p class="state on">Records are kept in ${esc(c.storage)}</p></section></div>`;
  $$("[data-try]").forEach(f => f.onsubmit = async e => { e.preventDefault(); const w = f.dataset.try, out = $("[aria-live]", f), b = $("button", f); b.disabled = true;
    try { const x = await post("try/" + w, { a: $(`#${w}_a`).value, b: $(`#${w}_b`)?.value }); const rows = w === "sanctions" ? [["Result", x.state === "clear" ? "No match" : x.state === "hit" ? x.hits.map(h => `${h.listed}, ${h.score}% match. ${h.about ? cap(h.about) + ". " : ""}${h.source}`).join("; ") : x.why]] : [["Result", { found: w === "ifsc" ? "Branch found" : "Registered", missing: "Not registered", down: "No response", valid: "Account found", invalid: "Account not found", bad_ifsc: "IFSC not found", blocked: "Restricted" }[x.state]], ["Name", x.legal_name || x.name], ["Status", x.status], [w === "ifsc" ? "Branch" : "Address", x.address], ["Branch code", x.code], ["Details", x.why]];
      out.innerHTML = `<table class="fields" style="margin-top:14px">${rows.filter(y => y[1]).map(([k, y]) => `<tr><th scope="row">${k}</th><td>${esc(y)}</td></tr>`).join("")}</table>`; } catch (y) { out.innerHTML = `<p class="err">${esc(y.message)}</p>`; } b.disabled = false; });
}

// ---------- shell
function portal(buyer, purpose, mail) { $("#buyer").textContent = buyer; $("#purpose").textContent = purpose; $("#footco").textContent = buyer; if (mail) { $("#footmail").textContent = mail; $("#footmail").href = "mailto:" + mail; } document.title = `${purpose} | ${buyer}`; }
function setBadge(n) { const b = $("#waiting"); b.hidden = !n; b.textContent = n; b.setAttribute("aria-label", n + " under review"); }
async function badge() { try { setBadge((await get("submissions")).runs.filter(r => r.waiting_on === "us").length); } catch {} }
const PAGES = { "": inbox, tests, vendors, connections, check, apply, change, track, policy }, OUTSIDE = ["apply", "change", "track", "policy"];
async function route() {
  const v = ++view; clearTimeout(timer); $$("dialog[open]").forEach(d => d.close()); const [, page = "", id] = nav.here().split("/"); document.body.classList.toggle("vendor", OUTSIDE.includes(page));
  $$(".bar nav a").forEach(a => a.getAttribute("href") === "#/" + (page === "check" ? "" : page) ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")); scrollTo(0, 0); if (!OUTSIDE.includes(page)) document.title = "Countersign";
  try { await (PAGES[page] || inbox)(v, id); if (v === view) main.focus({ preventScroll: true }); }
  catch (e) { if (v === view) main.innerHTML = `<div class="empty"><h2>This page could not be loaded</h2><p>${esc(e.message)}</p>${OUTSIDE.includes(page) ? "" : `<a class="button" href="#/">Go to applications</a>`}</div>`; }
}
$$("dialog button[value]").forEach(b => b.onclick = e => { e.preventDefault(); b.closest("dialog").close(b.value); });
$("#ask").onclose = async () => { if ($("#ask").returnValue !== "yes") return; $("#ask").returnValue = ""; try { await post("reset"); setBadge(0); toast("Data reset"); route(); } catch (e) { toast(e.message); } };
addEventListener("hashchange", route); route();
