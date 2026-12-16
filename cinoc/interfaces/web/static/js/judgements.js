/* Page Erreurs : donner le même avis à plusieurs erreurs.
 *
 * Chaque ligne porte la place de son erreur (vue, chaîne, document, rang) ; le bouton
 * envoie les lignes cochées à data-endpoint (JSON + en-tête CSRF), puis la page se
 * recharge et relit le carnet. Sans script, ni cases ni formulaire ne se montrent
 * (aucun contrôle mort). Un refus du serveur s'affiche tel quel. */
(function () {
  "use strict";

  var form = document.querySelector(".judge-form");
  if (!form) return;
  var boxes = Array.prototype.slice.call(document.querySelectorAll("[data-place]"));
  var all = document.querySelector("[data-judge-all]");
  var count = form.querySelector("[data-judge-count]");
  var error = form.querySelector(".note-error");

  function chosen() { return boxes.filter(function (box) { return box.checked; }); }

  function refresh() {
    var n = chosen().length;
    count.textContent = String(n);
    form.querySelectorAll("button").forEach(function (b) { b.disabled = n === 0; });
    all.checked = n > 0 && n === boxes.length;
  }

  document.querySelectorAll("[data-judge]").forEach(function (el) { el.hidden = false; });
  boxes.forEach(function (box) { box.addEventListener("change", refresh); });
  all.addEventListener("change", function () {
    boxes.forEach(function (box) { box.checked = all.checked; });
    refresh();
  });
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var payload = {
      status: event.submitter.value,
      author: form.elements.author.value.trim(),
      text: form.elements.text.value,
      places: chosen().map(function (box) { return JSON.parse(box.dataset.place); }),
    };
    fetch(form.dataset.endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Cinoc-CSRF": "1" },
      body: JSON.stringify(payload),
    }).then(function (reply) {
      if (reply.ok) { window.location.reload(); return; }
      reply.json().then(
        function (body) { error.textContent = String(body.detail || reply.status); },
        function () { error.textContent = String(reply.status); }
      );
    });
  });
  refresh();
})();
