/* Nouveau run — les étapes d'une chaîne : une brique et ses réglages, par étape.
 *
 * Rend ce que le catalogue décrit (GET /api/recipes, lu par recipes.js) et en
 * relit la demande. Sert deux endroits : le composeur d'une chaîne et le contrôle
 * de segmentation. Rien n'est écrit ici d'une brique : rôle, disponibilité,
 * réglages requis ou non, choix et modèles viennent du serveur.
 */
(function () {
  "use strict";

  var words = document.getElementById("recipe-steps");
  if (!words) return;
  var models = {};
  var fieldSeq = 0;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function text(key) {
    return words.getAttribute("data-" + key) || "";
  }

  function brickOf(step, kind) {
    for (var i = 0; i < step.bricks.length; i++) {
      if (step.bricks[i].kind === kind) return step.bricks[i];
    }
    return null;
  }

  // Une ligne par étape : le rôle en clair, la brique choisissable, ses
  // réglages ; une étape facultative s'ouvre par sa case.
  function stepRow(step, index, onChange) {
    var row = el("div", "recipe-step");
    var id = "recipe-step-" + (++fieldSeq);
    var head = el("label", "recipe-step-head", (index + 1) + ". " + step.role_label);
    head.setAttribute("for", id);
    var body = el("div", "recipe-step-body");
    if (step.optional) {
      var toggle = el("input");
      toggle.type = "checkbox";
      toggle.id = "recipe-optional-" + (++fieldSeq);
      toggle.name = "optional." + step.step;
      toggle.setAttribute("data-optional", step.step);
      toggle.addEventListener("change", function () {
        body.hidden = !toggle.checked;
        onChange();
      });
      var wrap = el("label", "recipe-step-head");
      wrap.htmlFor = toggle.id;
      wrap.appendChild(toggle);
      wrap.appendChild(document.createTextNode(
        " " + text("optional") + " " + step.role_label));
      row.appendChild(wrap);
      body.hidden = true;
    } else {
      row.appendChild(head);
    }
    var picker = el("select", "select");
    picker.id = id;
    picker.setAttribute("data-step", step.step);
    picker.setAttribute("data-role", step.role);
    step.bricks.forEach(function (brick) {
      var opt = el("option", "", brick.kind + (brick.available ? "" :
        " — " + text("unavailable") + " (" + brick.detail + ")"));
      opt.value = brick.kind;
      opt.disabled = !brick.available;
      opt.selected = brick.kind === step.default;
      picker.appendChild(opt);
    });
    // Défaut indisponible ici : la première brique qui tourne, s'il y en a.
    if (picker.selectedIndex < 0 || picker.options[picker.selectedIndex].disabled) {
      var first = Array.prototype.filter.call(picker.options, function (o) {
        return !o.disabled;
      })[0];
      picker.value = first ? first.value : "";
    }
    body.appendChild(picker);
    if (step.fanout) body.appendChild(el("span", "dropzone-meta", text("fanout")));
    var params = el("div", "recipe-params");
    body.appendChild(params);
    row.appendChild(body);
    picker.addEventListener("change", function () {
      renderParams(step, picker.value, params, onChange);
      onChange();
    });
    renderParams(step, picker.value, params, onChange);
    return row;
  }

  function renderParams(step, kind, box, onChange) {
    box.textContent = "";
    var brick = brickOf(step, kind);
    if (!brick) return;
    var fold = el("details", "recipe-settings");
    fold.appendChild(el("summary", "dropzone-meta", text("settings")));
    brick.params.forEach(function (param) {
      var field = el("label", "comp-field");
      field.appendChild(el("span", "comp-label", param.label));
      var input = paramInput(param);
      // id + name : un champ sans eux est signalé (remplissage, lecteurs
      // d'écran) ; le libellé le désigne par `for`, pas seulement en l'englobant.
      input.id = "recipe-param-" + (++fieldSeq);
      input.name = step.step + "." + param.name;
      field.htmlFor = input.id;
      input.setAttribute("data-param", param.name);
      input.setAttribute("data-type", param.type);
      input.setAttribute("data-step", step.step);
      input.addEventListener(input.type === "checkbox" ? "change" : "input", onChange);
      field.appendChild(input);
      (param.required ? box : fold).appendChild(field);
    });
    if (fold.children.length > 1) box.appendChild(fold);
  }

  function paramInput(param) {
    var input;
    if (param.type === "bool") {
      input = el("input");
      input.type = "checkbox";
      input.checked = param.default === true;
      input.setAttribute("data-default", String(param.default === true));
      return input;
    }
    if (param.choices.length) {
      input = el("select", "select");
      if (!param.required && param.choices.indexOf("") < 0) param.choices.unshift("");
      param.choices.forEach(function (choice) {
        var label = choice === "" ? "—" : String(choice);
        if (choice === "" && param.default !== null) label += " " + text("default") + " " + param.default;
        var opt = el("option", "", label);
        opt.value = String(choice);
        input.appendChild(opt);
      });
      return input;
    }
    input = el(param.name === "prompt" ? "textarea" : "input", "input");
    if (input.tagName === "INPUT") {
      input.type = param.secret ? "password" : param.type === "str" ? "text" : "number";
      if (param.type === "float") input.step = "any";
    } else {
      input.rows = 3;
    }
    if (param.default !== null) input.placeholder = text("default") + " " + param.default;
    input.required = param.required;
    if (param.models_url) suggestModels(input, param.models_url);
    return input;
  }

  // Les modèles du fournisseur, demandés **en direct** (même origine, mis en
  // cache) : rien de codé ; liste indisponible → saisie libre, et le pourquoi.
  function suggestModels(input, url) {
    var listId = "recipe-models-" + (++fieldSeq);
    var list = el("datalist");
    list.id = listId;
    input.setAttribute("list", listId);
    var pending = models[url] || fetch(url).then(function (r) {
      return r.ok ? r.json() : { models: [] };
    }).catch(function () { return { models: [] }; });
    models[url] = pending;
    pending.then(function (data) {
      var names = (data.models || []).map(function (m) { return m.name; });
      names.forEach(function (name) {
        var opt = el("option");
        opt.value = name;
        list.appendChild(opt);
      });
      input.title = names.length ? names.length + " " + text("models") :
        text("models-none") + (data.unavailable ? " " + data.unavailable : "");
      if (input.parentNode) input.parentNode.appendChild(list);
    });
  }

  function value(input) {
    var type = input.getAttribute("data-type");
    if (type === "bool") {
      var on = input.checked;
      return String(on) === input.getAttribute("data-default") ? null : on;
    }
    var raw = input.value.trim();
    if (!raw) return null;
    return type === "int" || type === "float" ? Number(raw) : raw;
  }

  // Ce que les étapes affichées dans ``host`` demandent — la forme d'une entrée
  // de ``entries``, sans son nom —, ou la raison pour laquelle rien ne part.
  function collect(host) {
    var off = {};
    var optional = [];
    host.querySelectorAll("[data-optional]").forEach(function (box) {
      if (box.checked) optional.push(box.getAttribute("data-optional"));
      else off[box.getAttribute("data-optional")] = true;
    });
    var choices = {};
    var params = {};
    var pickers = host.querySelectorAll("select[data-role]");
    for (var i = 0; i < pickers.length; i++) {
      var step = pickers[i].getAttribute("data-step");
      if (off[step]) continue;
      if (!pickers[i].value) return { problem: ["unrunnable", step] };
      choices[step] = pickers[i].value;
    }
    var inputs = host.querySelectorAll("[data-param]");
    for (var j = 0; j < inputs.length; j++) {
      var owner = inputs[j].getAttribute("data-step");
      if (off[owner]) continue;
      var v = value(inputs[j]);
      var name = inputs[j].getAttribute("data-param");
      if (v === null && inputs[j].required) return { problem: ["missing", name] };
      if (v !== null) (params[owner] = params[owner] || {})[name] = v;
    }
    return {
      request: { choices: choices, params: params, optional: optional },
    };
  }

  window.cinocSteps = { row: stepRow, collect: collect, el: el };
})();
