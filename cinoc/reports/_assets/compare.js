/* Comparaison de deux runs — 100 % client, zéro réseau (rapport autonome).
 *
 * Lit les données CER du run courant (bloc JSON inerte embarqué), laisse le
 * visiteur charger un second RunResult JSON depuis son disque (FileReader,
 * plafond 50 Mo), calcule les deltas CER par moteur et les affiche dans un
 * bandeau sticky. Script STATIQUE (son sha256 est épinglé dans la CSP des
 * réponses /reports/). Aucune donnée n'est insérée via innerHTML (anti-XSS :
 * tout texte issu du fichier passe par textContent). */
(function () {
  "use strict";
  var MAX_BYTES = 50 * 1024 * 1024;
  var btn = document.getElementById("cinoc-compare-btn");
  var input = document.getElementById("cinoc-compare-file");
  var dataEl = document.getElementById("cinoc-compare-data");
  if (!btn || !input || !dataEl) return;

  var current;
  try {
    current = JSON.parse(dataEl.textContent) || {};
  } catch (e) {
    return;
  }
  var currentCer = current.cer || {};
  var currentOther = current.other_quality || {};
  var currentPolicy = current.failure_policy;
  var SCHEMA = 7;
  // Politique d'échec -> qualité que mesure l'agrégat principal du run, et la
  // légende de l'autre qualité : les noms et phrases de la section, dans la
  // langue du rapport (le rapport les écrit pour chacune des deux politiques).
  var QUALITY = current.qualities || {};
  var LEGENDS = current.legends || {};
  var RENOTATION =
    "Re-notez le run depuis son archive (cinoc run --resume-dir <archive> --offline).";

  function policyOf(run) {
    var policy = run && run.manifest && run.manifest.failure_policy;
    return policy === "empty_page" ? "empty_page" : "exclude";
  }

  function describePolicy(policy) {
    return policy + " (qualité " + (QUALITY[policy] || "inconnue") + ")";
  }

  function cerScore(list) {
    if (!Array.isArray(list)) return null;
    for (var j = 0; j < list.length; j++) {
      var s = list[j];
      if (s && s.metric === "cer" && typeof s.value === "number" && isFinite(s.value)) {
        return s;
      }
    }
    return null;
  }

  // Le CER principal de chaque pipeline d'un run chargé et, quand elle diffère
  // (valeur ou support), son autre qualité avec sa couverture.
  function cerMaps(run) {
    var main = {};
    var other = {};
    var pipelines = run && run.pipelines;
    if (!Array.isArray(pipelines)) return { main: main, other: other };
    // L'agrégat principal n'est pas stocké : il se dérive de la politique
    // d'échec du run (exclude -> conditionnel, empty_page -> opérationnel).
    var operational = policyOf(run) === "empty_page";
    var mainKey = operational ? "operational_aggregate" : "conditional_aggregate";
    var otherKey = operational ? "conditional_aggregate" : "operational_aggregate";
    for (var i = 0; i < pipelines.length; i++) {
      var p = pipelines[i];
      if (!p || typeof p.pipeline !== "string") continue;
      var s = cerScore(p[mainKey]);
      if (!s) continue;
      var key = p.pipeline + " · " + (p.view || "");
      main[key] = s.value;
      var o = cerScore(p[otherKey]);
      if (o && (o.value !== s.value || o.support !== s.support)) {
        other[key] = { value: o.value, support: o.support, expected: o.expected };
      }
    }
    return { main: main, other: other };
  }

  function otherPolicyOf(policy) {
    return policy === "empty_page" ? "exclude" : "empty_page";
  }

  function pct(x) {
    return (x * 100).toFixed(2) + " %";
  }

  // « conditionnelle 10,00 % (opérationnelle 20,00 %, 2/2) » : le principal d'un
  // côté, et son autre qualité avec sa couverture quand elle diffère.
  function sideText(value, other, policy) {
    var text = (QUALITY[policy] || policy) + " " + pct(value);
    if (other) {
      var expected = other.expected === null || other.expected === undefined ? "?" : other.expected;
      text +=
        " (" + (QUALITY[otherPolicyOf(policy)] || otherPolicyOf(policy)) + " " +
        pct(other.value) + ", " + other.support + "/" + expected + ")";
    }
    return text;
  }

  function fmtDelta(x) {
    return (x > 0 ? "+" : "") + (x * 100).toFixed(2) + " pt";
  }

  function banner() {
    var el = document.getElementById("cinoc-compare-banner");
    if (!el) {
      el = document.createElement("div");
      el.id = "cinoc-compare-banner";
      document.body.appendChild(el);
    }
    return el;
  }

  function addRow(parent, key, delta, detail) {
    var row = document.createElement("span");
    row.className =
      "cb-row " + (delta > 0 ? "worse" : delta < 0 ? "better" : "same");
    var k = document.createElement("span");
    k.className = "cb-key";
    k.textContent = key;
    var d = document.createElement("span");
    d.className = "cb-delta";
    d.textContent = fmtDelta(delta);
    row.appendChild(k);
    row.appendChild(d);
    if (detail) {
      var v = document.createElement("span");
      v.className = "cb-detail";
      v.textContent = detail;
      row.appendChild(v);
    }
    parent.appendChild(row);
  }

  function render(loaded, otherPolicy) {
    var otherMap = loaded.main;
    var otherOther = loaded.other;
    var el = banner();
    el.textContent = "";
    var keys = Object.keys(currentCer).sort();
    var shown = 0;
    var title = document.createElement("span");
    title.className = "cb-title";
    title.textContent = "Δ CER (run chargé − ce rapport)";
    el.appendChild(title);
    // Deux runs sous des politiques différentes ne mesurent pas la même qualité :
    // le Δ d'un CER conditionnel avec un CER opérationnel n'est pas un écart de
    // pipeline. On le dit, avec la politique de chaque run (N11).
    var policies = document.createElement("span");
    policies.className = "cb-policy";
    var mine = currentPolicy === "empty_page" ? "empty_page" : "exclude";
    policies.textContent =
      "ce rapport : " +
      describePolicy(mine) +
      " · run chargé : " +
      describePolicy(otherPolicy) +
      (mine !== otherPolicy
        ? " — politiques différentes : ce Δ compare deux qualités, pas deux pipelines."
        : ".");
    el.appendChild(policies);
    var detailed = false;
    for (var i = 0; i < keys.length; i++) {
      var key = keys[i];
      if (!(key in otherMap)) continue;
      // L'autre qualité de chaque côté, quand elle diffère de son principal :
      // sans elle, rien ne dit ce que mesurait chaque côté du Δ (B3).
      var detail = "";
      if (key in currentOther || key in otherOther) {
        detail =
          "ce rapport : " + sideText(currentCer[key], currentOther[key], mine) +
          " → run chargé : " + sideText(otherMap[key], otherOther[key], otherPolicy);
        detailed = true;
      }
      addRow(el, key, otherMap[key] - currentCer[key], detail);
      shown++;
    }
    if (shown === 0) {
      el.textContent = "Aucun moteur commun à comparer.";
      el.className = "compare-banner empty";
    } else {
      if (detailed) {
        var legend = document.createElement("span");
        legend.className = "cb-legend";
        legend.textContent =
          (LEGENDS[mine] || "") +
          (mine !== otherPolicy && LEGENDS[otherPolicy]
            ? " Run chargé : " + LEGENDS[otherPolicy]
            : "");
        el.appendChild(legend);
      }
      el.className = "compare-banner";
    }
  }

  btn.addEventListener("click", function () {
    input.click();
  });
  input.addEventListener("change", function () {
    var file = input.files && input.files[0];
    if (!file) return;
    if (file.size > MAX_BYTES) {
      window.alert("Fichier trop volumineux (> 50 Mo).");
      return;
    }
    var reader = new FileReader();
    reader.onload = function () {
      var other;
      try {
        other = JSON.parse(String(reader.result));
      } catch (e) {
        window.alert("JSON invalide.");
        return;
      }
      // Un JSON sans schema_version, ou d'un autre schéma que le 7, n'a pas le
      // sens d'agrégat de celui-ci : refusé, jamais relu comme courant (N10) ;
      // un schema_version qui n'est pas un entier (« 7 », « v7 ») l'est en le disant.
      // Limite acceptée : JSON.parse ne distingue pas 7.0 de 7 (JavaScript n'a
      // qu'un type numérique), donc un fichier qui porte 7.0 passe ici comme 7 ; le
      // chargeur Python, qui fait foi, le refuse (entier strict).
      if (other && typeof other === "object" && other.schema_version !== undefined &&
          !Number.isInteger(other.schema_version)) {
        window.alert(
          "Run refusé : schema_version " + JSON.stringify(other.schema_version) +
            " n'est pas un entier (not an integer). " + RENOTATION
        );
        return;
      }
      if (!other || typeof other !== "object" || other.schema_version !== SCHEMA) {
        window.alert(
          "Run refusé : schema_version " +
            (other && other.schema_version !== undefined ? other.schema_version : "absent") +
            ", attendu " + SCHEMA + ". " + RENOTATION
        );
        return;
      }
      render(cerMaps(other), policyOf(other));
    };
    reader.readAsText(file);
  });
})();
