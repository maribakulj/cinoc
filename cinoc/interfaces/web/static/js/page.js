/* La page d'un document : la ligne choisie, l'agrandissement, le clavier.
 *
 * Tout ce qui se lit est déjà dans la page, rendu par le serveur ; ce script ne
 * fait que montrer de plus près. La ligne choisie est dans l'ancre de l'URL
 * (#l12) : un lien d'une erreur ou d'une preuve y mène, et elle survit au
 * rechargement qui suit un avis.
 */
(function () {
  "use strict";

  function all(selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  }

  // --- Agrandissement ------------------------------------------------------
  var ZOOMS = [1, 1.5, 2, 3, 4];
  var figure = document.querySelector(".doc-image .doc-figure");
  var tools = document.querySelector("[data-zoom]");
  if (figure && tools) {
    var zoom = 0;
    var picture = figure.querySelector("img");
    tools.hidden = false;
    var buttons = all("[data-zoom-by]", tools);
    var showZoom = function () {
      figure.style.setProperty("--zoom", ZOOMS[zoom]);
      tools.querySelector("output").textContent = ZOOMS[zoom] * 100 + " %";
      buttons[0].disabled = zoom === 0;
      buttons[1].disabled = zoom === ZOOMS.length - 1;
      if (zoom && picture.src.indexOf("large=1") < 0) picture.src += "?large=1";
    };
    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        zoom += Number(button.dataset.zoomBy);
        showZoom();
        bringBox(true);
      });
    });
    showZoom();
  }

  // --- Ligne choisie -------------------------------------------------------
  var rows = all(".read-line");
  var focus = document.querySelector("[data-focus]");
  var current = -1;
  var pending = null;

  function bringBox(always) {
    var scroller = document.querySelector(".doc-scroll");
    var box = rows[current] && document.getElementById("l" + rows[current].dataset.line);
    if (!box || !scroller) return;
    var a = box.getBoundingClientRect(), b = scroller.getBoundingClientRect();
    if (!always && a.top >= b.top && a.bottom <= b.bottom && a.left >= b.left && a.right <= b.right) return;
    scroller.scrollTop += a.top - b.top - (b.height - a.height) / 2;
    scroller.scrollLeft += a.left - b.left - Math.max(0, (b.width - a.width) / 2);
  }

  function select(index) {
    if (!focus || index < 0 || index >= rows.length) return;
    current = index;
    var row = rows[index], line = row.dataset.line;
    all(".read-line[aria-current], .doc-line[aria-current]").forEach(function (el) {
      el.removeAttribute("aria-current");
    });
    row.setAttribute("aria-current", "true");
    var box = document.getElementById("l" + line);
    if (box) box.setAttribute("aria-current", "true");
    all("[data-focus-number]").forEach(function (el) { el.textContent = line; });
    all(".note-form [name=line]").forEach(function (el) { el.value = line; });

    var copy = row.querySelector(".read-rows").cloneNode(true);
    all("[hidden]", copy).forEach(function (el) { el.hidden = false; });
    focus.querySelector("[data-focus-rows]").replaceChildren(copy);
    focus.hidden = false;
    var ends = all("[data-line-by]", focus);
    ends[0].disabled = index === 0;
    ends[1].disabled = index === rows.length - 1;

    var image = focus.querySelector("img");
    clearTimeout(pending);
    if (row.dataset.image) {
      // Passer vite sur dix lignes ne demande qu'une image au serveur.
      pending = setTimeout(function () {
        image.src = row.dataset.image;
        image.hidden = false;
      }, image.hidden ? 0 : 120);
    } else {
      image.hidden = true;
    }
    history.replaceState(null, "", "#l" + line);
    bringBox(false);
  }

  function byLine(line) {
    return rows.findIndex(function (row) { return row.dataset.line === String(line); });
  }

  function fromHash() {
    var id = decodeURIComponent(window.location.hash.slice(1));
    if (/^l\d+$/.test(id)) return byLine(id.slice(1));
    var target = id && document.getElementById(id);
    return target && target.dataset.atLine ? byLine(target.dataset.atLine) : -1;
  }

  if (focus && rows.length) {
    var first = fromHash();
    if (first < 0) {
      first = rows.findIndex(function (row) { return row.classList.contains("flagged"); });
    }
    select(Math.max(first, 0));
    window.addEventListener("hashchange", function () { select(fromHash()); });
    all('a[href^="#l"]').forEach(function (link) {
      link.addEventListener("click", function (event) {
        event.preventDefault();
        select(byLine(link.getAttribute("href").slice(2)));
      });
    });
    all("[data-line-by]").forEach(function (button) {
      button.addEventListener("click", function () {
        select(current + Number(button.dataset.lineBy));
      });
    });
    all("[data-note-line]").forEach(function (box) {
      var field = box.form.querySelector("[name=line]");
      var follow = function () { field.disabled = !box.checked; };
      box.addEventListener("change", follow);
      follow();
    });
  }

  // --- Clavier ---------------------------------------------------------------
  document.addEventListener("keydown", function (event) {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName)) return;
    var key = event.key;
    if (key === "j" || key === "k") {
      select(current + (key === "j" ? 1 : -1));
      return;
    }
    // Les flèches défilent une image agrandie tant qu'elle a le focus.
    if (event.target.classList.contains("doc-scroll")) return;
    var link = document.querySelector(
      key === "ArrowLeft" ? "[data-prev]" : key === "ArrowRight" ? "[data-next]" : "[data-none]"
    );
    if (link) window.location.assign(link.href);
  });
})();
