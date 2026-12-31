"use strict";
// The entrance to the team dashboard: one button, or a name and password when the server asks for them. On success the same address returns the dashboard, on the page that was asked for.
const form = document.querySelector("#signin"), err = form.querySelector(".err"), button = form.querySelector("button");
form.onsubmit = async e => {
  e.preventDefault(); err.hidden = true; button.disabled = true;
  try {
    const r = await fetch("/api/signin", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: form.querySelector("#name")?.value, password: form.querySelector("#password")?.value }) });
    if (r.ok) return location.reload();
    err.textContent = (await r.json().catch(() => ({}))).detail || "Unable to sign in. Please try again.";
  } catch { err.textContent = "Unable to reach the server. Check your connection and try again."; }
  err.hidden = false; button.disabled = false; form.querySelector("#password")?.select();
};
