/* Page Runs : suit les runs en cours et borne la comparaison à deux runs.
 * Sans ce script la page reste entière : la liste, la recherche et la
 * comparaison sont rendues par le serveur. */
(function () {
  "use strict";

  var TERMINAL = { done: true, failed: true, cancelled: true };

  function follow(strip) {
    var url = "/api/runs/" + encodeURIComponent(strip.dataset.job);
    var bar = strip.querySelector(".job-bar");
    var text = strip.querySelector(".job-text");
    var stop = strip.querySelector("[data-job-stop]");
    var es = new EventSource(url + "/events");

    function onState(ev) {
      var job = JSON.parse(ev.data);
      if (job.total) {
        bar.max = job.total;
        bar.value = job.done;
        text.textContent = strip.dataset.progress
          .replace("{done}", job.done)
          .replace("{total}", job.total);
      }
      if (TERMINAL[job.state]) {
        es.close();
        window.location.reload();
      }
    }
    ["pending", "running", "done", "failed", "cancelled"].forEach(function (s) {
      es.addEventListener(s, onState);
    });

    stop.hidden = false;
    stop.addEventListener("click", function () {
      stop.disabled = true;
      stop.textContent = strip.dataset.stopping;
      fetch(url + "/cancel", {
        method: "POST",
        headers: { "X-Cinoc-CSRF": "1" },
      }).catch(function () {
        stop.disabled = false;
      });
    });
  }

  document
    .querySelectorAll('[data-state="pending"], [data-state="running"]')
    .forEach(follow);

  var button = document.querySelector("[data-compare]");
  if (!button) return;
  var picked = [];
  var boxes = Array.prototype.slice.call(
    document.querySelectorAll('input[name="run"]')
  );
  function refresh() {
    button.disabled = picked.length !== 2;
  }
  boxes.forEach(function (box) {
    if (box.checked) picked.push(box);
    box.addEventListener("change", function () {
      picked = picked.filter(function (b) { return b !== box; });
      if (box.checked) picked.push(box);
      if (picked.length > 2) picked.shift().checked = false;
      refresh();
    });
  });
  refresh();
})();
