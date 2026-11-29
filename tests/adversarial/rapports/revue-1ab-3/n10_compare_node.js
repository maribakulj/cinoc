// N10/N11 — exécute compare.js sous node avec un DOM minimal ; charge des JSON
// v5, v6, v7, sans schema_version, "7" (chaîne), tableau, et deux politiques.
const fs = require("fs"), vm = require("vm");
const [src, current, ...files] = process.argv.slice(2);
function el(id) { return { id, children: [], textContent: "", className: "", listeners: {},
  appendChild(c) { this.children.push(c); }, addEventListener(t, f) { this.listeners[t] = f; }, click() {} }; }
function text(e) { return (e.children.length ? e.children.map(text).join(" | ") : e.textContent); }
for (const f of files) {
  const els = { "cinoc-compare-btn": el("btn"), "cinoc-compare-file": el("file"), "cinoc-compare-data": el("data") };
  els["cinoc-compare-data"].textContent = current;
  const alerts = [];
  const body = el("body");
  const document = { getElementById: (id) => els[id] || null, createElement: () => el(""), body };
  body.appendChild = function (c) { this.children.push(c); els[c.id] = c; };
  const content = f.startsWith("inline:") ? f.slice(7) : fs.readFileSync(f, "utf8");
  function FileReader() { this.readAsText = () => { this.result = content; this.onload(); }; }
  const ctx = { document, window: { alert: (m) => alerts.push(m) }, FileReader, JSON, Object, Array, isFinite, String };
  vm.runInNewContext(fs.readFileSync(src, "utf8"), ctx);
  els["cinoc-compare-file"].files = [{ size: content.length }];
  els["cinoc-compare-file"].listeners.change();
  const banner = els["cinoc-compare-banner"];
  console.log((f.startsWith("inline:") ? f.slice(0, 60) : f.split("/").slice(-3).join("/")), "=>", alerts.length ? "ALERTE: " + alerts[0] : "BANDEAU: " + (banner ? text(banner).slice(0, 400) : "(rien)"));
}
