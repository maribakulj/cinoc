/* Nouveau run — la demande : une question, un corpus, des chaînes, une mesure.
 *
 * Ce que la page montre EST un LaunchRequest (le corps de POST /api/runs). À chaque
 * changement, POST /api/runs/plan dit ce qu'il ferait — pages, unités, appels
 * payants, avertissements — ou pourquoi il serait refusé : « Ce qui sera lancé »
 * ne calcule rien lui-même, il montre la réponse du serveur, et « Lancer » n'est
 * offert que si ce plan passe.
 *
 * recipes.js donne les chaînes (prêtes, composées, ou la campagne de
 * segmentation) ; run_follow.js envoie et suit. Un secret ne sort jamais d'un
 * export : la forme exportée est celle du serveur, qui le retire et le nomme
 * (withheld_secrets) ; l'import le redemande (D-299). Une spec complète déposée
 * part par POST /api/runs/spec (instance privée).
 */
(function () {
  "use strict";

  var http = window.cinocHttp;
  var PLAN_DELAY = 350;

  function byId(id) { return document.getElementById(id); }

  function wireNormalizationPreview() {
    var btn = document.getElementById("norm-preview-btn");
    var sample = document.getElementById("norm-sample");
    var config = document.getElementById("norm-config");
    var select = document.getElementById("normalization");
    var out = document.getElementById("norm-result");
    if (!btn || !sample || !out) return;
    btn.addEventListener("click", function () {
      var payload = { sample: sample.value };
      var custom = config && config.value ? config.value.trim() : "";
      if (custom) payload.config = custom;
      else if (select && select.value) payload.profile = select.value;
      out.textContent = "…";
      http.postJson("/api/normalization/preview", payload).then(function (r) {
        out.textContent = r.ok
          ? r.body.normalized || ""
          : "Erreur : " + (r.body.detail || r.status);
      });
    });
  }

  function each(selector, fn) {
    Array.prototype.forEach.call(document.querySelectorAll(selector), fn);
  }

  // Un champ de nombre : vide → absent (``null``), jamais zéro.
  function number(id) {
    var field = byId(id);
    var raw = field ? field.value.trim() : "";
    return raw === "" ? null : Number(raw);
  }

  wireNormalizationPreview();
  var form = byId("launch-form");
  var panel = byId("launch-plan");
  var launchBtn = byId("launch");
  var queueList = byId("queue-list");
  var queueTpl = byId("queue-row-tpl");
  var feedback = byId("config-feedback");
  var recipes = window.cinocRecipes;
  if (!form || !panel || !launchBtn || !queueList || !queueTpl || !http) return;

  var question = "compare";
  // Les chaînes composées, par question ; ``slots`` garde, pour chacune, les
  // secrets qu'un import a retirés — le champ reste affiché une fois ressaisi.
  var queues = { compare: [], alto: [] };
  var slots = { compare: [], alto: [] };
  var withheld = [];
  var running = false;
  var ready = false;
  var asked = 0;
  var timer = null;

  function say(key) { return panel.getAttribute("data-" + key) || ""; }

  function corpus() { return document.querySelector('input[name="corpus"]:checked'); }

  /* ---- La question, et ce qu'elle demande au corpus ---- */

  function fits(card) {
    if (question === "compare") return true;
    return card.dataset.alto === "1" &&
      (question === "alto" || card.dataset.layout === "1");
  }

  function showCorpora() {
    var search = byId("corpus-filter");
    var wanted = search ? search.value.trim().toLowerCase() : "";
    var shown = 0;
    each("[data-corpus]", function (card) {
      var ok = fits(card);
      var input = card.querySelector("input");
      if (!ok) input.checked = false;
      card.hidden = !ok || (!input.checked && wanted !== "" &&
        card.textContent.toLowerCase().indexOf(wanted) < 0);
      if (ok) shown += 1;
    });
    each("[data-corpus-none]", function (note) {
      note.hidden = shown > 0 || note.getAttribute("data-corpus-none") !== question;
    });
  }

  function ask(next) {
    question = next;
    each("[data-question]", function (button) {
      button.setAttribute(
        "aria-pressed", String(button.getAttribute("data-question") === next)
      );
    });
    each("[data-for]", function (part) {
      part.hidden = part.getAttribute("data-for").split(" ").indexOf(next) < 0;
    });
    showCorpora();
    if (next !== "segmentation") {
      recipes.show(next);
      renderQueue();
    }
    showChains();
    changed();
  }

  // Les chaînes d'un contrôle de segmentation sont celles de son unité.
  function showChains() {
    var unit = byId("campaign-unit");
    if (!unit) return;
    each("[data-in-units]", function (row) {
      row.hidden = row.getAttribute("data-in-units").split(" ").indexOf(unit.value) < 0;
    });
    byId("triage-fields").hidden = !byId("triage").checked;
  }

  /* ---- Les chaînes composées ---- */

  function renderQueue() {
    var queue = queues[question] || [];
    queueList.textContent = "";
    queue.forEach(function (entry, i) {
      var node = queueTpl.content.firstElementChild.cloneNode(true);
      var summary = recipes.describe(entry);
      node.querySelector(".queue-label").textContent = summary.label;
      node.querySelector(".queue-meta").textContent = summary.meta;
      node.querySelector(".queue-remove").addEventListener("click", function () {
        queue.splice(i, 1);
        slots[question].splice(i, 1);
        renderQueue();
        changed();
      });
      recipes.secretFields(node.querySelector(".queue-secrets"), entry,
        slots[question][i] || [], queueList.getAttribute("data-secret-label") || "");
      queueList.appendChild(node);
    });
  }

  /* ---- La demande ---- */

  function withScoring(cfg) {
    var chosen = corpus();
    if (chosen) cfg.corpus_id = chosen.value;
    if (byId("normalization").value) cfg.normalization = byId("normalization").value;
    if (byId("char-exclude").value) cfg.char_exclude = byId("char-exclude").value;
    if (byId("metric-profile").value) cfg.metric_profile = byId("metric-profile").value;
    if (byId("detailed-analyses").checked) cfg.detailed_analyses = true;
    if (byId("run-name").value.trim()) cfg.name = byId("run-name").value.trim();
    if (number("repeat") !== null) cfg.repeat = number("repeat");
    if (number("budget") !== null) cfg.budget = number("budget");
    return cfg;
  }

  // La campagne demandée, ou ce qui lui manque encore.
  function campaign() {
    var steps = recipes.campaign();
    if (steps.problem) return { problem: recipes.problem(steps.problem[0], steps.problem[1]) };
    var request = {
      unit: byId("campaign-unit").value,
      choices: steps.request.choices,
      params: steps.request.params,
    };
    var missing = withheld.filter(function (mark) {
      var step = mark.split(".")[0];
      return !(request.params[step] || {})[mark.slice(step.length + 1)];
    });
    if (missing.length) request.withheld_secrets = missing;
    if (byId("triage").checked) {
      request.triage_threshold = number("triage-threshold");
      request.triage_confidence = number("triage-confidence");
      if (request.triage_threshold === null || request.triage_confidence === null) {
        return { problem: say("triage") };
      }
    }
    return { request: request };
  }

  // Ce qui part, ou la raison pour laquelle rien ne peut partir.
  function demand() {
    if (question === "segmentation") {
      var asked = campaign();
      if (asked.problem) return asked;
      return { request: withScoring({ segmentation: asked.request }) };
    }
    var entries = recipes.checked().concat(queues[question]);
    if (!entries.length) return { problem: say("no-chain") };
    return { request: withScoring({ entries: entries }) };
  }

  /* ---- Ce qui sera lancé ---- */

  function block(reason) {
    ready = false;
    byId("plan-blocked").textContent = reason;
    launchBtn.disabled = true;
  }

  function fill(text, values) {
    return text.replace(/\{(\w+)\}/g, function (_, key) { return values[key]; });
  }

  function count(key, n) { return fill(say(n === 1 ? key + "-one" : key), { n: n }); }

  function paid(estimate) {
    if (!estimate.billed_calls) return say("free");
    var text = (estimate.calls_bounded ? "" : say("at-least") + " ") + estimate.billed_calls;
    if (estimate.eur_bounded !== null) {
      text += " · " + fill(say("eur"), {
        n: estimate.eur_bounded.toLocaleString(document.documentElement.lang),
        currency: estimate.currency,
      });
    }
    return text;
  }

  function showPlan(plan) {
    byId("plan-empty").hidden = true;
    byId("plan-facts").hidden = false;
    var repeat = number("repeat") || 1;
    byId("plan-units").textContent = count("units", plan.units);
    byId("plan-product").textContent = [
      count("chains", plan.pipelines.length), count("pages", plan.documents),
    ].concat(repeat > 1 ? [count("passes", repeat)] : []).join(" × ");
    byId("plan-corpus").textContent = plan.corpus;
    byId("plan-paid").textContent = paid(plan.estimate);
    var notes = byId("plan-notes");
    notes.textContent = "";
    plan.notes.concat(
      plan.independence ? [say("independence")] : []
    ).forEach(function (text) {
      var item = document.createElement("li");
      item.textContent = text;
      notes.appendChild(item);
    });
    if (plan.refusal) {
      block(plan.refusal);
      return;
    }
    byId("plan-blocked").textContent = "";
    ready = true;
    launchBtn.disabled = running;
  }

  function hidePlan(reason) {
    byId("plan-empty").hidden = false;
    byId("plan-facts").hidden = true;
    byId("plan-notes").textContent = "";
    block(reason);
  }

  function refresh() {
    var mine = ++asked;
    var wanted = demand();
    if (!corpus()) return hidePlan(say("no-corpus"));
    if (wanted.problem) return hidePlan(wanted.problem);
    http.postJson("/api/runs/plan", wanted.request).then(function (r) {
      if (mine !== asked) return;
      if (r.ok) showPlan(r.body);
      else hidePlan(refusal(r));
    }, function () {
      if (mine === asked) hidePlan(say("neterror"));
    });
  }

  function refusal(r) {
    return typeof r.body.detail === "string" ? r.body.detail : say("invalid");
  }

  // Le plan d'avant ne vaut plus dès que la demande change : « Lancer » attend
  // la réponse du suivant.
  function changed() {
    ready = false;
    launchBtn.disabled = true;
    asked += 1;
    window.clearTimeout(timer);
    timer = window.setTimeout(refresh, PLAN_DELAY);
  }

  /* ---- Configuration : la même demande, dans un fichier ---- */

  function exportConfig() {
    var wanted = demand();
    if (wanted.problem) {
      feedback.textContent = wanted.problem;
      return;
    }
    http.postJson("/api/runs/config", wanted.request).then(function (r) {
      if (!r.ok) {
        feedback.textContent = refusal(r);
        return;
      }
      var a = document.createElement("a");
      a.href = "data:application/json;charset=utf-8," +
        encodeURIComponent(JSON.stringify(r.body.config || {}, null, 2));
      a.download = "cinoc-config.json";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
    });
  }

  function applyConfig(cfg) {
    queues = { compare: [], alto: [] };
    slots = { compare: [], alto: [] };
    var asks = cfg.segmentation;
    withheld = (asks && asks.withheld_secrets) || [];
    byId("normalization").value = cfg.normalization || "";
    byId("char-exclude").value = cfg.char_exclude || "";
    byId("metric-profile").value = cfg.metric_profile || "standard";
    byId("detailed-analyses").checked = cfg.detailed_analyses === true;
    byId("run-name").value = cfg.name || "";
    if (byId("repeat")) byId("repeat").value = cfg.repeat || 1;
    if (byId("budget")) byId("budget").value = cfg.budget === undefined ? "" : cfg.budget;
    if (asks && byId("campaign-unit")) {
      ask("segmentation");
      recipes.fillCampaign(asks);
      byId("campaign-unit").value = asks.unit;
      byId("triage").checked = asks.triage_threshold !== undefined;
      byId("triage-threshold").value =
        asks.triage_threshold === undefined ? "" : asks.triage_threshold;
      byId("triage-confidence").value =
        asks.triage_confidence === undefined ? "" : asks.triage_confidence;
      showChains();
    } else {
      queues.compare = (cfg.entries || []).slice();
      slots.compare = queues.compare.map(function (entry) {
        return (entry.withheld_secrets || []).slice();
      });
      ask("compare");
    }
    each('input[name="corpus"]', function (input) {
      input.checked = input.value === cfg.corpus_id;
    });
    showCorpora();
    changed();
  }

  function importConfig(file) {
    file.text().then(JSON.parse).then(function (parsed) {
      return http.postJson("/api/runs/config", parsed);
    }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      applyConfig(r.body.config || {});
      var secrets = withheld.length || queues.compare.some(function (entry) {
        return (entry.withheld_secrets || []).length;
      });
      feedback.textContent = feedback.dataset.loaded +
        (secrets ? " " + feedback.dataset.secrets : "");
    }).catch(function () {
      feedback.textContent = feedback.dataset.invalid || "invalid";
    });
  }

  /* ---- Lancer ---- */

  function launch(url, payload) {
    running = true;
    launchBtn.disabled = true;
    byId("demo-run").disabled = true;
    window.cinocFollow.launch(url, payload, function () {
      running = false;
      launchBtn.disabled = !ready;
      byId("demo-run").disabled = false;
    });
  }

  launchBtn.addEventListener("click", function () {
    var wanted = demand();
    if (ready && !running && wanted.request) launch("/api/runs", wanted.request);
  });
  byId("demo-run").addEventListener("click", function () { launch("/api/runs", {}); });

  window.cinocForm = {
    changed: changed,
    add: function (entry) {
      queues[question].push(entry);
      slots[question].push([]);
      renderQueue();
      changed();
    },
  };

  each("[data-question]", function (button) {
    button.addEventListener("click", function () {
      ask(button.getAttribute("data-question"));
    });
  });
  // Corpus, mesure, nom : tout champ statique de la page recalcule le plan. Les
  // champs que recipes.js fabrique le disent eux-mêmes.
  each("[data-plan]", function (field) {
    field.addEventListener("input", function () { showChains(); changed(); });
  });
  if (byId("corpus-filter")) byId("corpus-filter").addEventListener("input", showCorpora);
  byId("config-export").addEventListener("click", exportConfig);
  byId("config-import").addEventListener("change", function () {
    var input = byId("config-import");
    if (input.files && input.files[0]) importConfig(input.files[0]);
    input.value = "";
  });

  // La porte « spec complète » : un fichier déposé part tel quel, sur le corpus
  // choisi ; le serveur applique les mêmes gardes (D-299).
  var specInput = byId("spec-file");
  if (specInput) {
    specInput.addEventListener("change", function () {
      var file = specInput.files && specInput.files[0];
      if (!file || running) return;
      if (!corpus()) {
        byId("plan-blocked").textContent = say("no-corpus");
        return;
      }
      file.text().then(function (text) {
        specInput.value = "";
        launch("/api/runs/spec", { corpus_id: corpus().value, spec: text });
      });
    });
  }

  var linked = new URLSearchParams(window.location.search).get("corpus");
  if (linked) {
    each('input[name="corpus"]', function (input) {
      if (input.value === linked) input.checked = true;
    });
  }
  ask("compare");
})();
