/* Un run lancé de la page : partir, suivre, arrêter, montrer où lire.
 *
 * benchmark.js remplit la demande ; ce script l'envoie, suit le flux d'événements
 * (SSE) et rend la main. « Arrêter » demande l'annulation coopérative
 * (POST /api/runs/{id}/cancel, RunControl) ; l'état « annulé » arrive par le flux,
 * comme les autres. Le serveur reste la source de vérité des erreurs : le client
 * ne traduit que les états HTTP.
 *
 * Pose aussi l'écriture partagée des trois scripts de la page
 * (window.cinocHttp) : JSON et en-tête CSRF, la seule forme que le serveur accepte.
 */
(function () {
  "use strict";

  var CSRF = "X-Cinoc-CSRF";
  var STATES = ["pending", "running", "done", "failed", "cancelled"];
  var TERMINAL = { done: 1, failed: 1, cancelled: 1 };

  function fetchJson(url, opts) {
    return fetch(url, opts).then(function (res) {
      return res.json().then(
        function (body) {
          return { ok: res.ok, status: res.status, body: body };
        },
        function () {
          return { ok: res.ok, status: res.status, body: {} };
        }
      );
    });
  }

  // Écriture : JSON + en-tête CSRF, la seule forme qu'accepte le serveur.
  function postJson(url, payload) {
    var headers = { "Content-Type": "application/json" };
    headers[CSRF] = "1";
    return fetchJson(url, {
      method: "POST",
      headers: headers,
      body: JSON.stringify(payload || {}),
    });
  }

  window.cinocHttp = { fetchJson: fetchJson, postJson: postJson };

  var launchBtn = document.getElementById("launch");
  var statusEl = document.getElementById("run-status");
  var resultEl = document.getElementById("run-result");
  if (!launchBtn || !statusEl || !resultEl) return;
  var logEl = document.getElementById("run-log");
  var logShell = document.getElementById("run-log-shell");
  var runBox = document.getElementById("run-box");
  var progressWrap = document.getElementById("run-progress");
  var progressBar = document.getElementById("run-progress-bar");
  var progressText = document.getElementById("run-progress-text");
  var stopBtn = document.getElementById("run-stop");
  var currentJob = null;

  function stateText(state) {
    return statusEl.getAttribute("data-state-" + state) || state;
  }

  function errorText(response) {
    var detail = response && response.body && response.body.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
    var specific = resultEl.getAttribute("data-error-" + response.status);
    return specific || resultEl.dataset.errorFallback || ("HTTP " + response.status);
  }

  function resetRunFeedback(launchingText) {
    statusEl.textContent = launchingText || "…";
    resultEl.textContent = "";
    if (logEl) logEl.textContent = "";
    if (logShell) {
      logShell.hidden = false;
    }
  }

  // Une unité terminée : « [3/16] pipeline · document — fait », la ligne
  // de `cinoc run` ; une transition d'état : l'heure et l'état, traduit.
  function appendLog(state, job) {
    if (!logEl) return;
    var line = document.createElement("div");
    if (job.document_id) {
      var issue = logEl.getAttribute("data-outcome-" + job.outcome) || job.outcome;
      line.textContent = "[" + job.done + "/" + job.total + "] " +
        job.pipeline + " · " + job.document_id + " — " + issue;
    } else {
      line.textContent = (job.updated_at || "—") + "  ·  " + stateText(state);
    }
    logEl.appendChild(line);
  }

  function updateProgress(job) {
    if (!progressWrap || !progressBar) return;
    var total = job.total || 0;
    var doneN = job.done || 0;
    if (total <= 0) return;
    progressWrap.hidden = false;
    var pct = Math.round((doneN / total) * 100);
    progressBar.style.width = pct + "%";
    var rail = document.getElementById("run-progress-rail");
    if (rail) rail.setAttribute("aria-valuenow", String(pct));
    if (progressText) progressText.textContent = doneN + " / " + total;
  }

  function resetProgress() {
    if (progressBar) progressBar.style.width = "0%";
    if (progressText) progressText.textContent = "";
    if (progressWrap) progressWrap.hidden = true;
  }

  function subscribe(jobId, onTerminal) {
    var es = new EventSource("/api/runs/" + encodeURIComponent(jobId) + "/events");
    var finished = false;

    function done(state, job) {
      if (finished) return;
      finished = true;
      es.close();
      onTerminal(state, job || {});
    }

    STATES.forEach(function (state) {
      es.addEventListener(state, function (ev) {
        var job = JSON.parse(ev.data);
        statusEl.textContent = stateText(state);
        appendLog(state, job);
        updateProgress(job);
        if (TERMINAL[state]) done(state, job);
      });
    });

    es.onerror = function () {
      if (es.readyState === EventSource.CLOSED) done("failed", {});
    };
  }

  // « Arrêter » : visible le temps d'un run. Demande l'annulation
  // coopérative ; l'état « annulé » arrive par le flux SSE, comme les autres.
  function showStop(jobId) {
    currentJob = jobId;
    if (!stopBtn) return;
    stopBtn.textContent = stopBtn.dataset.label || stopBtn.textContent;
    stopBtn.disabled = false;
    stopBtn.hidden = false;
  }

  function hideStop() {
    currentJob = null;
    if (!stopBtn) return;
    var hadFocus = document.activeElement === stopBtn;
    stopBtn.hidden = true;
    if (hadFocus) launchBtn.focus();
  }

  if (stopBtn) {
    stopBtn.dataset.label = stopBtn.textContent;
    stopBtn.addEventListener("click", function () {
      if (!currentJob) return;
      stopBtn.disabled = true;
      stopBtn.textContent = stopBtn.dataset.stopping || "…";
      postJson("/api/runs/" + encodeURIComponent(currentJob) + "/cancel").then(function (r) {
        if (!r.ok || !r.body.cancelled) {
          stopBtn.textContent = stopBtn.dataset.late || stopBtn.dataset.label;
        }
      });
    });
  }

  // Lancer un run et le suivre : poster, gérer l'erreur, suivre en SSE,
  // rendre la main.
  function launchAndFollow(url, payload, onEnd) {
    if (runBox) runBox.hidden = false;
    resetRunFeedback(launchBtn.dataset.launching);
    resetProgress();
    postJson(url, payload)
      .then(function (response) {
        if (!response.ok) {
          statusEl.textContent = "HTTP " + response.status;
          resultEl.textContent = errorText(response);
          onEnd();
          return;
        }
        showStop(response.body.job_id);
        subscribe(response.body.job_id, function (state, job) {
          hideStop();
          onEnd();
          reportTerminal(state, job);
        });
      })
      .catch(function () {
        statusEl.textContent = resultEl.dataset.neterror || "HTTP 0";
        resultEl.textContent = resultEl.dataset.errorFallback || "HTTP 0";
        onEnd();
      });
  }

  function reportTerminal(state, job) {
    if (state === "done" && job.report_name) {
      var link = document.createElement("a");
      link.href = "/reports/" + encodeURIComponent(job.report_name) +
        "/summary";
      link.className = "btn btn-primary";
      link.textContent = resultEl.dataset.open || "report";
      resultEl.appendChild(link);
      return;
    }
    if (state === "cancelled") {
      resultEl.textContent = resultEl.dataset.cancelled || "cancelled";
      return;
    }
    resultEl.textContent = job.error || (resultEl.dataset.errorFallback || "failed");
  }

  window.cinocFollow = { launch: launchAndFollow };
})();
