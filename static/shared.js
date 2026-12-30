"use strict";
// What both sides need: talking to the server, small helpers and moving between pages. The vendor portal is portal.js at /,
// the team dashboard is team.js at /team. Neither loads the other, and each can only call its own part of the server.
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cap = s => s[0].toUpperCase() + s.slice(1), plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const when = t => new Date(t * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const took = ms => ms == null || ms < 1 ? "" : ms < 950 ? ms + " ms" : (ms / 1000).toFixed(1) + " s";
const WORD = { approved: "Approved", pending: "Pending", rejected: "Rejected", failed: "Not processed", running: "In progress", queued: "Queued" }, BUSY = ["queued", "running"];
const API = `/api/${document.body.dataset.side}/`, main = $("#main"); let timer, view = 0;  // view changes on every navigation, so late answers for an old page are dropped

// ---------- talking to the server
const wire = {
  async call(method, path, body, files) {
    let r, o = { method };
    if (files && Object.keys(files).length) { o.body = new FormData(); o.body.append("body", JSON.stringify(body || {})); for (const k in files) o.body.append(k, files[k]); }
    else if (body) { o.body = JSON.stringify(body); o.headers = { "Content-Type": "application/json" }; }
    try { r = await fetch(API + path, o); } catch { throw new Error("Unable to reach the server. Check your connection and try again."); }
    const j = await r.json().catch(() => ({})); if (r.status === 401 && document.body.dataset.side === "team") { location.reload(); return new Promise(() => {}); } if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "The request could not be completed. Please try again."); return j;
  },
  image: p => API + p,
  async file(p, name) { const r = await fetch(API + p); return new File([await r.blob()], name, { type: "application/pdf" }); },
};
const nav = { here: () => location.hash.slice(1), go: p => { if (location.hash === "#" + p) route(); else location.hash = p; }, portal: p => `${location.origin}/#${p}` };  // portal: an address in the vendor portal, from either side
const get = p => wire.call("GET", p), post = (p, b, f) => wire.call("POST", p, b, f), go = nav.go;
function toast(t) { const e = $("#toast"); e.textContent = t; e.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove("on"), 4500); }
async function copy(t, ok) { try { await navigator.clipboard.writeText(t); toast(ok); } catch { toast("Copying is blocked by your browser. Select the text to copy it."); } }
const busyButton = async (b, fn) => { b.disabled = true; try { await fn(); } catch (e) { toast(e.message); } finally { b.disabled = false; } };

// One vocabulary everywhere: a pending application is either with the vendor or with us.
const outcome = (status, waiting) => status === "pending" ? (waiting === "vendor" ? ["vendor", "Action required"] : ["us", "Under review"]) : [status, WORD[status]];
const pill = (status, waiting) => { const [c, t] = outcome(status, waiting); return `<span class="pill ${c}">${t}</span>`; };

// ---------- pages. PAGES maps the first part of the address to a function, and "" is the first page.
let PAGES = {}, arriving = () => {}, lost = "";
async function route() {
  const v = ++view; clearTimeout(timer); $$("dialog[open]").forEach(d => d.close()); const [, page = "", id] = nav.here().split("/"), known = page in PAGES; arriving(page); scrollTo(0, 0);
  try { await PAGES[known ? page : ""](v, id); if (v === view) main.focus({ preventScroll: true }); }
  catch (e) { if (v === view) main.innerHTML = `<div class="empty"><h2>This page could not be loaded</h2><p>${esc(e.message)}</p>${lost}</div>`; }
}
const begin = pages => { PAGES = pages; $$("dialog button[value]").forEach(b => b.onclick = e => { e.preventDefault(); b.closest("dialog").close(b.value); }); addEventListener("hashchange", route); route(); };
