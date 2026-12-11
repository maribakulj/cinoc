/* Le carnet de revue : écrire une note, juger un constat, donner un avis.
 *
 * Deux pages s'en servent : la page Document d'un rapport (un formulaire, des
 * verdicts sur les constats d'agent) et la page d'une inspection (un formulaire
 * par découpage de chaque page, D-422 : le bouton pressé donne le statut). Elles
 * sont rendues par le serveur et se lisent sans script ; écrire passe par POST
 * sur le data-endpoint du formulaire (JSON + en-tête CSRF), puis la page se
 * recharge et relit le carnet. Les formulaires et les boutons de verdict restent
 * cachés sans script (aucun contrôle mort). Les règles — statuts réservés aux
 * personnes, noms du run ou de l'inspection — sont celles du serveur : son refus
 * s'affiche tel quel.
 */
(function () {
  "use strict";

  function post(endpoint, payload, onError) {
    fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Cinoc-CSRF": "1" },
      body: JSON.stringify(payload),
    }).then(function (res) {
      if (res.ok) { window.location.reload(); return; }
      res.json().then(
        function (body) { onError(String(body.detail || res.status)); },
        function () { onError(String(res.status)); }
      );
    });
  }

  function ready(fn) {
    if (document.readyState !== "loading") fn();
    else document.addEventListener("DOMContentLoaded", fn);
  }

  function wire(form) {
    var endpoint = form.getAttribute("data-endpoint");
    var base = {
      document: form.getAttribute("data-document"),
      view: form.getAttribute("data-view"),
    };
    var error = form.querySelector(".note-error");
    function show(message) { error.textContent = message; }
    form.hidden = false;
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var payload = Object.assign({}, base);
      new FormData(form).forEach(function (value, key) {
        if (value === "") return;
        payload[key] = key === "line" ? Number(value) : value;
      });
      var pressed = event.submitter;
      if (pressed && pressed.name) payload[pressed.name] = pressed.value;
      post(endpoint, payload, show);
    });
    return { base: base, form: form, show: show, endpoint: endpoint };
  }

  ready(function () {
    var forms = Array.prototype.map.call(document.querySelectorAll(".note-form"), wire);
    if (!forms.length) return;
    var first = forms[0];
    document.querySelectorAll("[data-note-verdict]").forEach(function (button) {
      button.parentNode.hidden = false;
      button.addEventListener("click", function () {
        post(first.endpoint, {
          document: first.base.document,
          author: first.form.querySelector("[name=author]").value || "personne",
          answers: Number(button.getAttribute("data-answers")),
          verdict: button.getAttribute("data-note-verdict"),
        }, first.show);
      });
    });
  });
})();
