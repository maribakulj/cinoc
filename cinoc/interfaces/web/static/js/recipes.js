/* Nouveau run — les chaînes : ce que le catalogue de recettes permet de lancer ici.
 *
 * Lit GET /api/recipes et en tire trois choses pour benchmark.js (window.cinocRecipes) :
 * les chaînes prêtes (chaque étape a une brique disponible, aucun réglage à
 * remplir), qu'une case suffit à retenir ; le composeur, pour toutes les autres ;
 * et les deux étapes d'un contrôle de segmentation. Le lancement part de
 * benchmark.js, par POST /api/runs : un seul bouton, un seul suivi.
 *
 * recipe_steps.js rend les étapes et en relit les réglages.
 *
 * L'aperçu des régions (recette qui segmente) lit le segmenteur et l'adresse
 * de l'étape : POST /api/segmentation/run, puis GET /api/segmentation/preview.
 *
 * Le serveur reste la source de vérité : il dit quelles briques tournent ici
 * (disponibilité, mode public) et ce que chacune accepte ; le client n'invente
 * aucune règle, il n'empêche que ce que le serveur refuserait.
 */
(function () {
  "use strict";

  var http = window.cinocHttp;
  var steps = window.cinocSteps;

  // Aperçu de mise en page (recette qui segmente) : lance une segmentation sur
  // le corpus choisi, avec le segmenteur et l'adresse de l'étape, et injecte le
  // SVG des régions (rendu serveur). Un transport, gardé tel quel (D-298) ;
  // il vit ici parce qu'il lit les champs de l'étape que ce script rend.
  function wireSegPreview() {
    var btn = document.getElementById("seg-preview-btn");
    var container = document.getElementById("seg-preview");
    if (!btn || !container) return;
    var status = document.getElementById("seg-preview-status");

    function stepField(step, name) {
      var field = document.querySelector(
        '#recipe-steps [data-step="' + step + '"][data-param="' + name + '"]'
      );
      return field && field.value.trim();
    }

    function poll(jobId) {
      http.fetchJson("/api/runs/" + encodeURIComponent(jobId)).then(function (res) {
        var state = res.body && res.body.state;
        if (state === "done") {
          // Le sink clé le store par id propre → on lit le dernier layout persisté.
          fetch("/api/segmentation/preview")
            .then(function (r) {
              return r.ok ? r.text() : "";
            })
            .then(function (svg) {
              container.innerHTML = svg;
              if (status) status.textContent = "";
              btn.disabled = false;
            });
          return;
        }
        if (state === "failed" || state === "cancelled" || !res.ok) {
          if (status) {
            status.textContent =
              (res.body && res.body.error) || "HTTP " + res.status;
          }
          btn.disabled = false;
          return;
        }
        window.setTimeout(function () {
          poll(jobId);
        }, 1500);
      });
    }

    btn.addEventListener("click", function () {
      var checked = document.querySelector('input[name="corpus"]:checked');
      var corpusId = checked && checked.value;
      if (!corpusId) {
        if (status) status.textContent = btn.getAttribute("data-no-corpus") || "";
        return;
      }
      var segmenter = document.querySelector('#recipe-steps select[data-role="segmenter"]');
      var step = segmenter && segmenter.getAttribute("data-step");
      var payload = { corpus_id: corpusId, segmenter: segmenter ? segmenter.value : "" };
      if (stepField(step, "endpoint")) payload.endpoint = stepField(step, "endpoint");
      if (stepField(step, "token")) payload.token = stepField(step, "token");
      btn.disabled = true;
      if (status) status.textContent = status.getAttribute("data-running") || "…";
      http.postJson("/api/segmentation/run", payload).then(function (res) {
        if (!res.ok) {
          if (status) {
            status.textContent =
              (res.body && res.body.detail) || "HTTP " + res.status;
          }
          btn.disabled = false;
          return;
        }
        poll(res.body.job_id);
      });
    });
  }

  var cards = document.getElementById("recipe-cards");
  var stepsEl = document.getElementById("recipe-steps");
  var addBtn = document.getElementById("recipe-add");
  var status = document.getElementById("recipe-status");
  var segBox = document.getElementById("seg-preview-box");
  var readyEl = document.getElementById("ready-chains");
  var campaignEl = document.getElementById("campaign-steps");
  var composer = document.getElementById("composer");
  if (!steps || !cards || !stepsEl || !addBtn || !status || !readyEl) return;
  var lang = document.documentElement.lang === "en" ? "en" : "fr";
  var catalog = [];
  var campaignSteps = [];
  var question = "compare";
  var current = null;
  var failed = false;

  function say(key, extra) {
    status.textContent = (status.getAttribute("data-" + key) || "") +
      (extra ? " " + extra : "");
  }

  function changed() {
    if (window.cinocForm) window.cinocForm.changed();
  }

  function startsFromAlto(recipe) {
    return recipe.steps.some(function (s) { return s.role === "alto_source"; });
  }

  // Ce que la question posée laisse composer : tout, ou ce qui part d'un ALTO.
  function offered() {
    return question === "alto" ? catalog.filter(startsFromAlto) : catalog;
  }

  // L'entrée d'une chaîne prête : chaque étape obligatoire a **sa** brique,
  // disponible et sans rien à remplir — une autre à sa place changerait la question
  // (un vote de trois fois le même moteur). ``null`` : à composer.
  function readyEntry(recipe) {
    var choices = {};
    var complete = recipe.steps.every(function (step) {
      if (step.optional) return true;
      choices[step.step] = step.default;
      return step.bricks.some(function (b) {
        return b.kind === step.default && b.available &&
          !b.params.some(function (p) { return p.required; });
      });
    });
    return complete ? { recipe: recipe.name, choices: choices } : null;
  }

  function renderReady() {
    readyEl.textContent = "";
    offered().forEach(function (recipe) {
      // Une chaîne qui part d'un ALTO répond à sa propre question.
      if (question === "compare" && startsFromAlto(recipe)) return;
      var entry = readyEntry(recipe);
      if (!entry) return;
      var row = steps.el("label", "chain-row");
      var box = steps.el("input");
      box.type = "checkbox";
      box.name = "chain";
      box.id = "chain-" + recipe.name;
      box.value = recipe.name;
      // Corriger un ALTO ne laisse en général qu'une chaîne : elle est retenue.
      box.checked = question === "alto";
      box.addEventListener("change", changed);
      row.htmlFor = box.id;
      row.appendChild(box);
      var body = steps.el("span", "chain-text");
      body.appendChild(steps.el("span", "chain-title", recipe.title));
      body.appendChild(steps.el("span", "hint", recipe.description));
      body.appendChild(steps.el("span", "chain-bricks", describe(entry).meta));
      row.appendChild(body);
      readyEl.appendChild(row);
    });
    if (composer) composer.open = !readyEl.children.length;
  }

  function checkedEntries() {
    return Array.prototype.filter.call(
      readyEl.querySelectorAll("input"), function (box) { return box.checked; }
    ).map(function (box) { return readyEntry(recipeNamed(box.value)); });
  }

  function recipeNamed(name) {
    return catalog.filter(function (r) { return r.name === name; })[0];
  }

  function renderCards(recipes) {
    cards.textContent = "";
    recipes.forEach(function (recipe) {
      var id = "recipe-" + recipe.name;
      var card = steps.el("label", "recipe-card");
      card.setAttribute("for", id);
      var input = steps.el("input", "recipe-radio");
      input.type = "radio";
      input.name = "recipe";
      input.id = id;
      input.value = recipe.name;
      input.addEventListener("change", function () { select(recipe); });
      card.appendChild(input);
      var body = steps.el("span", "recipe-text");
      body.appendChild(steps.el("span", "recipe-title", recipe.title));
      body.appendChild(steps.el("span", "recipe-desc", recipe.description));
      card.appendChild(body);
      cards.appendChild(card);
    });
  }

  function select(recipe) {
    current = recipe;
    stepsEl.textContent = "";
    recipe.steps.forEach(function (step, index) {
      stepsEl.appendChild(steps.row(step, index, sync));
    });
    // L'aperçu des régions suit une recette qui segmente (benchmark.js lit
    // le segmenteur et son adresse dans les champs de l'étape).
    if (segBox) {
      segBox.hidden = !recipe.steps.some(function (s) {
        return s.role === "segmenter";
      });
    }
    sync();
  }

  // Titre et chaîne d'une entrée, pour la file — aussi pour une entrée
  // importée d'une configuration (benchmark.js l'appelle).
  function describe(request) {
    var recipe = recipeNamed(request.recipe);
    if (!recipe) return { label: request.recipe, meta: "" };
    var chain = recipe.steps.filter(function (s) {
      return !s.optional || (request.optional || []).indexOf(s.step) >= 0;
    }).map(function (s) {
      var kind = (request.choices || {})[s.step] || s.default;
      var model = ((request.params || {})[s.step] || {}).model;
      return kind + (model ? " (" + model + ")" : "");
    });
    return { label: recipe.title, meta: chain.join(" → ") };
  }

  function sync() {
    if (!current) {
      addBtn.disabled = true;
      return;
    }
    var entry = steps.collect(stepsEl);
    addBtn.disabled = !entry.request;
    if (entry.problem) say(entry.problem[0], entry.problem[1]);
    else status.textContent = "";
  }

  addBtn.addEventListener("click", function () {
    var entry = current && steps.collect(stepsEl);
    if (!entry || !entry.request || !window.cinocForm) return;
    entry.request.recipe = current.name;
    window.cinocForm.add(entry.request);
    say("added");
  });

  // Un secret retiré à l'export (withheld_secrets) : un champ masqué, marqué
  // « à ressaisir » tant qu'il est vide. Rempli, il rejoint les réglages de
  // l'étape et le marqueur tombe ; vidé, le marqueur revient — le serveur
  // refuse de lancer une entrée marquée, il ne devine jamais un secret.
  function secretFields(box, entry, marks, caption) {
    box.textContent = "";
    marks.forEach(function (mark) {
      var step = mark.split(".")[0];
      var name = mark.slice(step.length + 1);
      var field = steps.el("label", "comp-field queue-secret");
      field.appendChild(steps.el("span", "comp-label", name + " · " + step + " — " + caption));
      var input = steps.el("input", "input");
      input.type = "password";
      input.autocomplete = "off";
      input.required = true;
      var current = ((entry.params || {})[step] || {})[name];
      input.value = typeof current === "string" ? current : "";
      input.setAttribute("aria-invalid", input.value ? "false" : "true");
      input.addEventListener("input", function () {
        var v = input.value;
        var left = (entry.withheld_secrets || []).filter(function (m) { return m !== mark; });
        entry.params = entry.params || {};
        if (v) {
          (entry.params[step] = entry.params[step] || {})[name] = v;
        } else {
          if (entry.params[step]) delete entry.params[step][name];
          left.push(mark);
        }
        if (left.length) entry.withheld_secrets = left;
        else delete entry.withheld_secrets;
        input.setAttribute("aria-invalid", v ? "false" : "true");
        changed();
      });
      field.appendChild(input);
      box.appendChild(field);
    });
  }

  // Les étapes d'un contrôle de segmentation : un reconnaisseur, le même dans
  // chaque chaîne, et un segmenteur.
  function renderCampaign() {
    if (!campaignEl) return;
    campaignEl.textContent = "";
    campaignSteps.forEach(function (step, index) {
      campaignEl.appendChild(steps.row(step, index, changed));
    });
  }

  // Une campagne importée d'une configuration : ses briques, puis leurs réglages.
  function fillCampaign(campaign) {
    renderCampaign();
    campaignEl.querySelectorAll("select[data-role]").forEach(function (picker) {
      var kind = (campaign.choices || {})[picker.getAttribute("data-step")];
      if (!kind) return;
      picker.value = kind;
      picker.dispatchEvent(new Event("change"));
    });
    campaignEl.querySelectorAll("[data-param]").forEach(function (input) {
      var own = (campaign.params || {})[input.getAttribute("data-step")] || {};
      var v = own[input.getAttribute("data-param")];
      if (v === undefined) return;
      if (input.type === "checkbox") input.checked = v === true;
      else input.value = String(v);
    });
  }

  window.cinocRecipes = {
    describe: describe,
    secretFields: secretFields,
    checked: checkedEntries,
    campaign: function () {
      return campaignEl && campaignSteps.length ? steps.collect(campaignEl) :
        { problem: [failed ? "error" : "loading", ""] };
    },
    fillCampaign: fillCampaign,
    problem: function (key, extra) {
      return (status.getAttribute("data-" + key) || "") + (extra ? " " + extra : "");
    },
    show: function (asked) {
      question = asked;
      if (!catalog.length) return;
      current = null;
      stepsEl.textContent = "";
      if (segBox) segBox.hidden = true;
      status.textContent = "";
      renderReady();
      renderCards(offered());
      sync();
    },
  };
  wireSegPreview();

  say("loading");
  fetch("/api/recipes?lang=" + lang)
    .then(function (res) {
      if (!res.ok) throw new Error("HTTP " + res.status);
      return res.json();
    })
    .then(function (data) {
      catalog = data.recipes || [];
      campaignSteps = (data.segmentation || {}).steps || [];
      renderCampaign();
      window.cinocRecipes.show(question);
      changed();
    })
    .catch(function () {
      failed = true;
      say("error");
      changed();
    });
})();
