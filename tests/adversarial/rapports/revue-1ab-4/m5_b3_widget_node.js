// B3 (widget) et m5 (JS) : exécute compare.js sous node, DOM minimal.
// usage: node m5_b3_widget_node.js compare.js rapport.html fichier|inline:... ...
const fs = require("fs"), vm = require("vm");
const [src, report, ...files] = process.argv.slice(2);
const html = fs.readFileSync(report, "utf8");
const m = html.match(/<script[^>]*id="cinoc-compare-data"[^>]*>([\s\S]*?)<\/script>/);
if (!m) { console.log("pas de bloc cinoc-compare-data"); process.exit(1); }
const current = m[1];
function el(id) { return { id, children: [], textContent: "", className: "", listeners: {},
  appendChild(c) { this.children.push(c); }, addEventListener(t, f) { this.listeners[t] = f; }, click() {} }; }
function text(e) { return (e.children.length ? e.children.map(text).join(" | ") : e.textContent); }
for (const f of files) {
  const els = { "cinoc-compare-btn": el("btn"), "cinoc-compare-file": el("file"), "cinoc-compare-data": el("data") };
  els["cinoc-compare-data"].textContent = current;
  const alerts = [], body = el("body");
  const document = { getElementById: (id) => els[id] || null, createElement: () => el(""), body };
  body.appendChild = function (c) { this.children.push(c); els[c.id] = c; };
  const content = f.startsWith("inline:") ? f.slice(7) : fs.readFileSync(f, "utf8");
  function FileReader() { this.readAsText = () => { this.result = content; this.onload(); }; }
  vm.runInNewContext(fs.readFileSync(src, "utf8"), { document, window: { alert: (x) => alerts.push(x) }, FileReader, JSON, Object, Array, isFinite, String, Number });
  els["cinoc-compare-file"].files = [{ size: content.length }];
  els["cinoc-compare-file"].listeners.change();
  const b = els["cinoc-compare-banner"];
  console.log("--", f.startsWith("inline:") ? f.slice(0, 50) : f.split("/").pop(), "=>", alerts.length ? "ALERTE: " + alerts[0] : (b ? text(b) : "(rien)"));
}
