/* Page Document — le carnet de revue : écrire une note, juger un constat.
 *
 * La page est rendue par le serveur et se lit sans script ; écrire passe par
 * POST /api/reports/{nom}/notes (JSON + en-tête CSRF), puis la page se recharge
 * et relit le carnet. Le formulaire et les boutons de verdict restent cachés
 * sans script (aucun contrôle mort). Les règles — statuts réservés aux
 * personnes, noms du run — sont celles du serveur : son refus s'affiche tel
 * quel.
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

  ready(function () {
    var form = document.querySelector(".note-form");
    if (!form) return;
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
      post(endpoint, payload, show);
    });
    document.querySelectorAll("[data-note-verdict]").forEach(function (button) {
      button.parentNode.hidden = false;
      button.addEventListener("click", function () {
        post(endpoint, {
          document: base.document,
          author: form.querySelector("[name=author]").value || "personne",
          answers: Number(button.getAttribute("data-answers")),
          verdict: button.getAttribute("data-note-verdict"),
        }, show);
      });
    });
  });
})();
