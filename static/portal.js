"use strict";
// The vendor portal: register, follow an application, answer a request, change a bank account, read the policy.
// It knows nothing about our checks. The server sends it only what a vendor may see.

// ---------- questions, shared by the form, the bank change and the correction page
const HALF = new Set(["entity_type", "trade_name", "city", "postcode", "email", "phone", "bank_other", "bank_branch", "account_number", "bank_code", "bank_local", "sign_name", "sign_role", "staff_name", "staff_relation", "tax_id", "pan", "reg_number"]);
const TYPE = { email: "email", remit_email: "email", phone: "tel" }, AUTO = { legal_name: "organization", contact_name: "name", email: "email", phone: "tel", city: "address-level2", postcode: "postal-code", address: "street-address", sign_role: "organization-title" };
const UPPER = new Set(["tax_id", "pan", "bank_code", "udyam", "account_number"]), STAR = `<span class="req" aria-hidden="true">*</span>`;
function question(s, value) {
  const d = document.createElement("div"), id = "q_" + s.key, must = s.need === "must", star = must ? STAR : "", need = must ? 'aria-required="true"' : "", help = s.help ? `<p class="help" id="h_${s.key}">${esc(s.help)}</p>` : "", n = s.choices && Object.keys(s.choices).length, opt = ([k, t]) => `<option value="${k}" ${k === value ? "selected" : ""}>${esc(t)}</option>`; d.className = "q" + (HALF.has(s.key) ? " half" : ""); d.dataset.key = s.key; d.dataset.need = s.need;
  if (s.choices === "tick") d.innerHTML = `<label class="tick"><input type="checkbox" name="${s.key}" ${need} ${value === "yes" ? "checked" : ""}><span>${esc(s.label)}${star}</span></label>`;
  else if (s.choices && n <= 3) d.innerHTML = `<span class="label" id="l_${s.key}">${esc(s.label)}${star}</span>${help}<div class="pick" role="radiogroup" ${need} aria-labelledby="l_${s.key}">${Object.entries(s.choices).map(([k, t]) => `<label><input type="radio" name="${s.key}" value="${k}" ${k === value ? "checked" : ""}>${esc(t)}</label>`).join("")}</div>`;
  else if (s.choices) d.innerHTML = `<label for="${id}"><span>${esc(s.label)}</span>${star}</label>${help}<select id="${id}" name="${s.key}" ${need}><option value="">Select</option>${s.groups ? s.groups.map(([g, xs]) => `<optgroup label="${esc(g)}">${xs.map(opt).join("")}</optgroup>`).join("") : Object.entries(s.choices).map(opt).join("")}</select>`;
  else d.innerHTML = `<label for="${id}"><span>${esc(s.label)}</span>${star}</label>${help}<input id="${id}" name="${s.key}" ${need} type="${TYPE[s.key] || "text"}" ${s.key === "postcode" && s.example ? 'inputmode="numeric"' : ""} placeholder="${esc(s.example)}" value="${esc(value)}" maxlength="250" autocomplete="${AUTO[s.key] || "off"}" ${UPPER.has(s.key) ? 'autocapitalize="characters" spellcheck="false"' : ""} ${s.help ? `aria-describedby="h_${s.key}"` : ""}>`;
  if (s.hint) { const c = document.createElement("p"); c.className = "how"; c.textContent = s.hint; d.append(c); }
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
    this.root.innerHTML = (list.length > 1 ? `<label class="drop"><b>Attach all documents together</b><span>Drop your files here or browse. Each one is placed under the correct heading.</span><input type="file" multiple accept="application/pdf,image/jpeg,image/png,.pdf"></label>` : "") + list.map(d => { const f = held[d.slot], n = notes[d.slot]; return `<label class="paper ${f ? "has" : ""}" data-slot="${d.slot}"><b>${esc(cap(d.label))}${d.need === "must" ? STAR : " (optional)"}</b><em>${f ? "Replace" : "Browse"}</em><span>${f ? esc(f.name) : esc(d.help)}</span>${f || !d.why ? "" : `<span>${esc(d.why)}</span>`}${n ? `<i class="msg ${n.kind}">${esc(n.text)}</i>` : ""}<input type="file" ${d.need === "must" ? 'aria-required="true"' : ""} accept="application/pdf,image/jpeg,image/png,.pdf" aria-label="${esc(cap(d.label))}"></label>`; }).join("");
    $$("label.paper, label.drop", this.root).forEach(l => { const take = fs => l.dataset.slot ? this.put(l.dataset.slot, fs[0]) : this.sort([...fs]);
      $("input", l).onchange = e => e.target.files.length && take(e.target.files); l.ondragover = e => { e.preventDefault(); l.classList.add("over"); }; l.ondragleave = () => l.classList.remove("over"); l.ondrop = e => { e.preventDefault(); l.classList.remove("over"); e.dataTransfer.files.length && take(e.dataTransfer.files); }; });
  }
  ok(f) { if (!accepts(f)) { toast(`${f.name}: only PDF, JPG and PNG files are accepted.`); return false; } if (f.size > 10485760) { toast(`${f.name} exceeds the 10 MB limit.`); return false; } return true; }
  async look(f) { try { return await post("identify", {}, { extra: f }); } catch { return {}; } }
  judge(slot, r) { if (slot === "support") { this.notes[slot] = { kind: "good", text: "Attached" }; return; } const d = this.list.find(x => x.slot === slot); this.notes[slot] = r.problem ? { kind: "bad", text: r.problem } : r.slot === slot || !("slot" in r) || slot === "extra" ? { kind: "good", text: "Document recognised" } : r.slot ? { kind: "warn", text: `This appears to be a ${r.label}. Please check that the correct file is attached.` } : { kind: "warn", text: `This could not be recognised as a ${d?.label || "valid document"}. Please check that the correct file is attached.` }; if (!("slot" in r)) delete this.notes[slot]; }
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
      if (q && q.dataset.need !== s.need && !q.contains(document.activeElement)) { const now = question(s, this.form[s.key] ?? ""); q.replaceWith(now); q = now; }  // required in one country, optional in another
      if (!q) { q = question(s, this.form[s.key] ?? ""); at[s.section] ? at[s.section].after(q) : box.prepend(q); } else if (!s.choices) { const l = $("label span", q); if (l.textContent !== s.label) l.textContent = s.label; $("input", q).placeholder = s.example; }
      const how = $(".how", q); if (how && s.hint && how.textContent !== s.hint) how.textContent = s.hint; else if (how && !s.hint) how.remove(); else if (!how && s.hint) { const c = document.createElement("p"); c.className = "how"; c.textContent = s.hint; const m = $(".msg", q); m ? m.before(c) : q.append(c); }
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
const DRAFT = "countersign-draft"; let prefill = null, handed = null;
// Our team can open the form with a test vendor's answers already in it. The dashboard hands them to the tab it has just opened.
if (opener && location.hash.startsWith("#/apply/")) handed = new Promise(done => { addEventListener("message", e => { if (e.origin === location.origin && e.source === opener && e.data?.prefill) done(e.data.prefill); }); opener.postMessage({ ready: true }, location.origin); setTimeout(done, sessionStorage.getItem(DRAFT) ? 0 : 1500); });
const saved = { get() { try { return JSON.parse(sessionStorage.getItem(DRAFT)) || {}; } catch { return {}; } }, set(v) { try { sessionStorage.setItem(DRAFT, JSON.stringify(v)); } catch {} }, clear() { try { sessionStorage.removeItem(DRAFT); } catch {} } };
async function apply(v, token) {
  if (handed) { prefill = await handed || null; handed = null; }
  const s = await get("invite/" + token); if (v !== view) return; portal(s.buyer, "Vendor registration", s.contact);
  const draft = prefill?.form ? {} : saved.get(), form = prefill?.form || draft.form || {}, held = prefill?.files || {}, sample = prefill?.key || draft.sample; prefill = null;
  const ids = Object.keys(s.steps); let at = Math.min(draft.at || 0, ids.length - 1), reached = Math.max(at, draft.reached || 0, sample && !draft.form ? ids.length - 1 : 0);
  const INTRO = { papers: "PDF, JPG or PNG, up to 10 MB each." };
  main.innerHTML = `<ol class="trail"></ol><div class="wizard"><form class="sheet" id="wiz" novalidate><div class="head"><h1></h1>${LEGEND}</div><p class="soft" id="intro"></p><div id="recap"></div><div id="qs"></div><div id="pp"></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps"><button type="button" id="back">Back</button><button class="primary" id="next"></button></div></form></div>`;
  const store = () => saved.set({ form, at, reached, sample });
  const P = new Papers($("#pp"), held); let was = form.country;
  // Another country has other tax numbers and other banks, so what was typed for the first one no longer fits.
  const moved = () => { if (was) for (const k of ["tax_id", "pan", "reg_number", "udyam", "bank_name", "bank_other", "bank_branch", "account_number", "bank_code", "bank_local", "bank_country_reason"]) { form[k] = ""; const i = $(`#qs input[name=${k}]`); if (i) i.value = ""; F.seen.delete(k); }
    if (was || !form.bank_country) form.bank_country = form.country; was = form.country; F.plan(); };
  const F = new Form($("#qs"), form, {}, p => { if (form.country !== was) return moved(); store(); if (ids[at] === "papers") P.draw(p.documents); if (ids[at] === "confirm") recap(p); });
  const recap = p => { const row = q => `<div><dt>${esc(q.label)}</dt><dd>${esc(q.choices ? q.choices[form[q.key]] : form[q.key])}</dd></div>`; $("#recap").innerHTML = ids.slice(0, 5).map((k, i) => `<section class="recap"><div class="row"><h2>${esc(s.steps[k])}</h2><button type="button" class="link" data-to="${i}" aria-label="Edit ${esc(s.steps[k])}">Edit</button></div><dl>${k === "papers" ? p.documents.filter(d => held[d.slot]).map(d => `<div><dt>${esc(cap(d.label))}</dt><dd>${esc(held[d.slot].name)}</dd></div>`).join("") || "<div><dt>No documents attached</dt></div>" : p.fields.filter(q => q.step === k && form[q.key]).map(row).join("")}</dl></section>`).join(""); $$("[data-to]").forEach(b => b.onclick = () => show(+b.dataset.to)); };
  const missing = () => F.p.documents.filter(d => d.need === "must" && !held[d.slot]), lack = () => { missing().forEach(d => $(`[data-slot=${d.slot}]`).classList.add("gone")); $(".gone")?.scrollIntoView({ block: "center" }); };
  const show = async i => { at = i; reached = Math.max(reached, i); const k = ids[i]; F.filter = q => q.step === k; if (k === "bank") form.bank_country ||= form.country; if (k === "confirm" && !form.sign_name) form.sign_name = form.contact_name || "";
    $("#qs").innerHTML = ""; $("#pp").innerHTML = ""; $("#recap").innerHTML = ""; $("#ferr").hidden = true; $("#wiz h1").textContent = s.steps[k]; $("#intro").textContent = INTRO[k] || ""; $("#back").hidden = !i; $("#next").textContent = k === "confirm" ? "Submit application" : "Continue";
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
  const [x, y] = await Promise.all([get("change/" + id), get("policy")]); if (v !== view) return; portal(y.buyer_name, "Bank account change", y.contact_email);
  const held = {}, form = { country: x.country, bank_country: "IN" };
  main.innerHTML = `<div class="track"><h1>Bank account change</h1><p class="lede">${esc(x.legal_name)}, vendor ${esc(x.vendor_id)}. Payments continue to the account ending ${esc(x.account)} until this change is confirmed by phone on the number we already have, ending ${esc(x.phone)}.</p><form class="panel" id="chg" novalidate>${LEGEND}<div id="qs"></div><div id="pp"></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps"><button class="primary">Submit request</button></div></form></div>`;
  const P = new Papers($("#pp"), held), F = new Form($("#qs"), form, { kind: "bank_change", change: id }, p => P.draw(p.documents)); await F.plan(); if (v !== view) return;
  $("#chg").onsubmit = async e => { e.preventDefault(); const er = $("#ferr"); er.hidden = true; const b = $("#chg .primary"); b.disabled = true;
    try { if (!await F.ready()) return; const gone = F.p.documents.filter(d => d.need === "must" && !held[d.slot]); if (gone.length) throw new Error(`Please attach: ${gone.map(d => d.label).join(", ")}.`); go("/track/" + (await post(`change/${id}`, { form }, held)).token); } catch (z) { er.textContent = z.message; er.hidden = false; } finally { b.disabled = false; } };
}

// ---------- vendor: application status. The same link collects anything that is missing.
async function track(v, token) {
  const q = await get("track/" + token); if (v !== view) return; const chg = q.kind === "bank_change"; portal(q.buyer, chg ? "Bank account change" : "Vendor registration", q.contact_email);
  const n = q.asks.length, thing = chg ? "bank account change" : "application", mail = `<a href="mailto:${esc(q.contact_email)}">${esc(q.contact_email)}</a>`;
  const [cls, status, title, text] = { checking: ["running", "In progress", `Your ${thing} is being checked`, "This usually takes less than a minute. You may close this page and return using the same link."], asked: ["vendor", "Action required", n === 1 ? "One item needs your attention" : `${n} items need your attention`, "Please provide the information below. The rest of your application has been saved."],
    review: ["us", "Under review", `Your ${thing} is under review`, `Our team will respond within ${q.review_days} working days. No action is needed from you. ` + (chg ? "Payments will continue to your existing account until the review is complete." : "Please do not begin work or dispatch goods until your registration is approved.")],
    approved: ["approved", "Approved", chg ? "Your bank account has been updated" : "Your registration is approved", chg ? `Payments will be made to the account ending ${esc(q.account)}.` : `You can now receive purchase orders from ${esc(q.buyer)}. Payments will be made to the account ending ${esc(q.account)}.`],
    again: ["rejected", "Not approved", "Your application could not be processed", q.message.map(esc).join("</p><p class='lede'>")], duplicate: ["rejected", "Closed", "You already have an open application", q.message.map(esc).join("</p><p class='lede'>")], declined: ["rejected", "Not approved", `Your ${thing} was not approved`, `If you have questions about this decision, contact ${mail}.`] }[q.state];
  const mid = { checking: ["busy", "Verification", "In progress"], asked: ["now", "Verification", "Waiting for your response"], review: ["now", "Verification", "Under review by our team"], approved: ["done", "Verification", "Completed"], again: ["stop", "Verification", "Not completed"], duplicate: ["stop", "Verification", "Closed"], declined: ["stop", "Verification", "Completed"] }[q.state];
  main.innerHTML = `<div class="track"><div class="head"><span class="pill ${cls}">${status}</span><span class="small">Application number <b>${esc(q.ref)}</b></span></div><h1>${title}</h1><p class="lede">${text}</p>${n ? `<ol class="asks ${n === 1 ? "one" : ""}">${q.asks.map(a => `<li>${esc(a)}</li>`).join("")}</ol><form class="panel" id="fix" novalidate>${LEGEND}${q.explain ? `<label class="tick right"><input type="checkbox" id="right"><span>These details are already correct</span></label>` : ""}<div id="mend"><div class="qs" id="qs"></div><div id="pp"></div></div><div id="tell" hidden><div class="qs" id="tq"></div><div id="tp"></div></div><p class="err" id="ferr" role="alert" hidden></p><div class="steps"><button class="primary">Submit response</button></div></form>` : ""}
    ${q.state === "again" ? `<p style="margin-top:20px"><a class="button primary" href="#/apply/${esc(q.apply)}">Start a new application</a></p>` : ""}${q.change ? `<p style="margin-top:20px"><a class="button" href="#/change/${esc(q.change)}">Change bank account</a></p>` : ""}
    ${["checking", "review", "asked"].includes(q.state) ? `<p class="soft small keep">To check the status later, enter this application number and your email address on the <a href="#/">home page</a>.</p>` : ""}<h2 class="progress">Progress</h2><ol class="path"><li class="done"><b>Submitted</b><span>${when(q.sent)}</span></li><li class="${mid[0]}"><b>${mid[1]}</b><span>${mid[2]}</span></li>${["again", "declined"].includes(q.state) ? "" : `<li class="${q.state === "approved" ? "done" : ""}"><b>${chg ? "Account updated" : "Vendor approved"}</b><span>${q.state === "approved" ? when(q.updated) : "Pending"}</span></li>`}</ol></div>`;
  if (q.state === "checking") timer = setTimeout(() => track(v, token).catch(e => toast(e.message)), 1200);
  if (q.state === "review") timer = setTimeout(() => track(v, token).catch(() => {}), 4000);
  if (!n) return;
  const held = {}, qs = $("#qs"); q.fields.forEach(s => qs.append(question(s, s.value))); new Papers($("#pp"), held).draw(q.documents);
  // Not every difference is a mistake. The vendor may say that the details are right, give the reason and attach proof.
  const mine = {}, say = $("#right"), proof = new Papers($("#tp"), mine);
  if (say) {
    [{ key: "why", label: "Reason", need: "must", choices: q.explain }, { key: "old", label: "Earlier name of the business", need: "must", example: "" }, { key: "text", label: "Explanation", need: "good", example: "" }].forEach(s => $("#tq").append(question(s, "")));
    const need = () => { const w = $("[name=why]:checked")?.value, re = w === "renamed"; $("[data-key=old]").hidden = !re; $("[data-key=text]").hidden = !w; proof.draw(w ? [{ slot: "extra", label: re ? "certificate of name change" : "supporting document", help: re ? "Or any official document that shows both names" : "Anything that supports your explanation", need: re ? "must" : "good" }] : []); };
    $$("[name=why]").forEach(r => r.onchange = need); need(); say.onchange = () => { $("#mend").hidden = say.checked; $("#tell").hidden = !say.checked; };
  }
  $("#fix").onsubmit = async e => { e.preventDefault(); const b = $("#fix .primary"); b.disabled = true; try { await (say?.checked ? post("track/" + token, { form: { explain: readAnswers($("#tq")) } }, mine) : post("track/" + token, { form: readAnswers(qs) }, held)); scrollTo({ top: 0 }); await track(v, token); } catch (x) { $("#ferr").textContent = x.message; $("#ferr").hidden = false; b.disabled = false; } };
}

// ---------- vendor: policy
async function policy(v) {
  const p = await get("policy"); if (v !== view) return; portal(p.buyer_name, "Vendor Onboarding Policy", p.contact_email); const co = esc(p.buyer_name), mail = `<a href="mailto:${esc(p.contact_email)}">${esc(p.contact_email)}</a>`;
  const table = (h, rows) => `<div class="scroll"><table class="list plain"><thead><tr>${h.map(x => `<th scope="col">${x}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map((c, i) => i ? `<td>${c}</td>` : `<th scope="row">${c}</th>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const tag = (c, t) => `<span class="pill ${c}">${t}</span>`, byLength = xs => [...xs].sort((a, b) => a.length - b.length).map(x => `<li>${x}</li>`).join("");
  const S = [["Overview", `<p>This policy explains how a business becomes an approved vendor of ${co}, what we ask for and how applications are decided. It applies to every company, firm and individual that supplies goods or services to us. ${co} issues purchase orders and makes payments only to approved vendors, so please complete your registration before starting any work or dispatching any goods.</p>`],
    ["How to apply", `<ol><li>Open the vendor registration page of ${co} and select New vendor application.</li><li>Complete every field marked ${STAR}. An application cannot be submitted while required information is missing.</li><li>Attach the documents listed in section 3.</li><li>Submit the application.</li></ol><p>You will be able to check your application status on the <a href="#/">home page</a> by entering your unique application number and your email address.</p>`],
    ["Required documents", `${table(["Document", "Accepted format", "Required from"], p.documents.map(d => [esc(cap(d.name)), esc(d.accepted), esc(d.who)]))}<h3>Document standards</h3><ul>${byLength(["Valid on the date of submission.", "Issued in the legal name of the applicant, and unaltered.", "Complete and legible, with all edges of the page visible.", `PDF, JPG or PNG, up to 10 MB and ${p.max_pages} pages per file, without a password.`, "Proof of account must show the account holder's printed name, the account number and the IFSC."])}</ul>`],
    ["Assessment", `<p>Our team assesses every application in three stages.</p>${table(["Stage", "What we confirm"], [["Completeness", "All required information and documents are present, valid and in the correct format."], ["Consistency", "Names, tax numbers and bank details match across the application and every document."], ["Verification", "Details agree with tax authorities, banks, sanctions lists and our own records."]])}`],
    ["Outcomes", `${table(["Status", "Meaning", "Next step"], [[tag("approved", "Approved"), "All requirements are met.", "You can receive purchase orders."], [tag("vendor", "Action required"), "A detail or document is incorrect, unclear or out of date.", "Correct only the items listed on your application page."], [tag("us", "Under review"), "Our team is verifying the application.", `We respond within ${p.review_days} working days.`], [tag("rejected", "Not approved"), "The requirements of this policy are not met.", "See section 7."]])}<p>If an application still has open items after ${p.max_rounds} submissions, our team will call you to help resolve them.</p>`],
    ["Common reasons for return", `<p>Most returned applications need only a small correction. Your answers are saved, so only the items listed have to be entered again.</p>${table(["Reason", "How to resolve it"], [["Document illegible or incorrect", "Attach a clear copy of the document named in the request."], ["Document expired", "Attach the current document. If renewal is in progress, apply once it is issued."], ["GSTIN and PAN belong to different businesses", "Provide both for the business that will issue invoices."], ["Name does not match the document", "Enter the legal name exactly as printed on your tax registration, in English letters."], ["Proof of account shows no name", "Attach a cheque with your name printed on it, a bank letter or the first page of a statement."], ["GSTIN and address in different states", "Provide the GSTIN for the location you will supply from."], ["Bank details do not match the proof of account", "Correct the details, or attach proof for the account entered."], ["Details are right, but an older document differs", "Select These details are already correct, give the reason and attach proof, such as a certificate of name change."], ["Account not recognised by the bank", "Confirm the account number and IFSC with your bank."]])}`],
    ["When an application is not approved", `<p>An application is not approved in any of these cases:</p><ul><li>No valid tax identity is provided.<sup>*</sup></li><li>The tax registration is cancelled, suspended or inactive.<sup>*</sup></li><li>The business or its owners are subject to sanctions or debarment.</li><li>Information provided is false, misleading or altered.</li><li>The business, or an account or registration it uses, is connected to a vendor previously removed by the company.</li></ul><p class="footnote"><sup>*</sup> You may apply again once the issue is resolved.</p>`],
    ["Bank accounts and payments", `<ul><li>Payments are made only to an account in the legal name of the vendor. Sole proprietors may use an account in their own name or trade name.</li><li>If the account name differs, even slightly, we ask you to correct it. If the difference remains, our team reviews it.</li><li>Payment to a finance company or group company requires a signed authorisation letter and is confirmed by phone.</li><li>An account held outside the vendor's country requires an explanation and further review.</li><li>Micro and small enterprises registered under the MSMED Act are paid within the period required by that Act.</li><li>Every change of bank account is confirmed by calling the phone number already on record. Payments continue to the existing account until then.</li></ul>`],
    ["Conflicts of interest", `<p>Applicants must declare any owner or close relative who works for ${co}. A declared relationship does not affect the outcome, and the employee concerned takes no part in decisions about the vendor. Failure to declare a relationship may result in the application being declined.</p>`],
    ["Use of information", `<p>Information provided is used to assess the application, manage the vendor relationship, make payments and meet legal obligations. It may be shared with tax authorities, banks and verification providers for these purposes.</p>`],
    ["Contact", `<p>For questions about this policy or an application, write to ${mail}.</p>`]];
  const id = i => "s" + (i + 1);
  main.innerHTML = `<div class="policy"><nav aria-label="Contents"><h2>Contents</h2><ol>${S.map(([t], i) => `<li><button class="link" data-sec="${id(i)}">${t}</button></li>`).join("")}</ol></nav><article><header><h1>Vendor Onboarding Policy</h1><p>${co}</p></header>${S.map(([t, h], i) => `<section id="${id(i)}"><h2>${i + 1}. ${t}</h2>${h}</section>`).join("")}</article></div>`;
  $$("[data-sec]").forEach(b => b.onclick = () => $("#" + b.dataset.sec).scrollIntoView({ behavior: "smooth" }));
}

// ---------- vendor: first page
async function home(v) {
  const h = await get("home"); if (v !== view) return; portal(h.buyer, "Vendor registration", h.contact); const going = saved.get().form;
  main.innerHTML = `<section class="hero"><h1>Register as a vendor of ${esc(h.buyer)}</h1><p class="lede">Purchase orders and payments can be issued once you are an approved vendor. Please take a few minutes to complete your application. Our team will verify your details shortly.</p><div class="row"><a class="button primary big" href="#/apply/${esc(h.apply)}">${going ? "Continue application" : "New vendor application"}</a><a href="#/policy">Vendor Onboarding Policy</a></div></section>
    <div class="split"><section><h2>Vendor checklist</h2><p class="soft">Before starting a new application, please ensure you have these documents ready.</p><dl class="checklist">${h.documents.map(d => `<div><dt>${esc(cap(d.label))}</dt><dd>${esc(d.help)}</dd></div>`).join("")}</dl><p class="soft small">Some vendors need additional documents. See <a href="#/policy">section 3 of the policy</a>.</p></section>
    <section class="panel" id="status"><h2>Check application status</h2><form id="find" novalidate><div class="q"><label for="ref">Application number</label><input id="ref" maxlength="8" autocomplete="off" autocapitalize="characters" spellcheck="false"></div><div class="q"><label for="mail">Email address</label><input id="mail" type="email" maxlength="200" autocomplete="email"></div><p class="err" role="alert" hidden></p><p style="margin-top:18px"><button class="primary">View status</button></p></form></section></div>`;
  $("#find").onsubmit = async e => { e.preventDefault(); const b = $("#find button"), er = $("#find .err"); b.disabled = true; er.hidden = true; try { go("/track/" + (await post("lookup", { ref: $("#ref").value, email: $("#mail").value })).token); } catch (x) { er.textContent = x.message; er.hidden = false; } finally { b.disabled = false; } };
}

// ---------- shell
function portal(buyer, purpose, mail) { $("#buyer").textContent = buyer; $("#footco").textContent = buyer; if (mail) { $("#footmail").textContent = mail; $("#footmail").href = "mailto:" + mail; } document.title = `${purpose} | ${buyer}`; }
lost = `<p style="margin-top:14px"><a class="button" href="#/">Vendor registration</a></p>`;
arriving = page => { $("#staff").hidden = ["apply", "change", "track"].includes(page); $$(".portal nav a").forEach(a => a.getAttribute("href") === "#/" + page ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")); };
begin({ "": home, apply, change, track, policy });
