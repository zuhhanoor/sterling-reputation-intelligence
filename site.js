// Sterling public website.
// The 3D orbit: real headlines about one person circle their standing. Each headline card moves along
// an ellipse; cards in front are larger, brighter and drawn over the orb, cards behind are smaller and dimmer.
// Hovering a card pauses the orbit. Also sends the early access form and opens the draft legal notes.
(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function signed(p) { p = Number(p) || 0; return p > 0 ? "+" + p : p < 0 ? "−" + Math.abs(p) : "0"; }
  // Google News headlines end with " - Publisher"; the publisher is already shown on the card.
  function cleanTitle(title, source) {
    var t = String(title || ""), end = " - " + (source || "");
    return source && t.slice(-end.length) === end ? t.slice(0, -end.length) : t;
  }

  // Shown only when the page is opened without the server (for example by double-clicking index.html).
  var EXAMPLE = {
    subject_name: "Example public figure", score: 64, band: "Positive", stories_in_score: 6,
    statement: [
      { title: "Foundation pledge draws wide praise", source_name: "Sample Wire", tone: "Positive", points: 2 },
      { title: "Analysts split on quarterly outlook", source_name: "Sample Digest", tone: "Neutral", points: 0 },
      { title: "Regulators open probe into latest deal", source_name: "Sample Times", tone: "Negative", points: -1 },
      { title: "Interview clip shared widely online", source_name: "Sample Video", tone: "Neutral", points: 0 },
      { title: "Partnership welcomed by researchers", source_name: "Sample Science", tone: "Positive", points: 1 },
      { title: "Launch was not a success, critics say", source_name: "Sample Tech", tone: "Negative", points: -2 }
    ]
  };

  // ------------------------------------------------------------------ the orbit
  var orbit = $("orbit"), scene = $("orbit-scene"), chips = [], paused = false, visible = true;
  var rings = [
    { speed: 0.00011, cards: [], rx: 200, ry: 66, path: document.querySelector(".orbit-path.p1") },
    { speed: -0.00007, cards: [], rx: 295, ry: 98, path: document.querySelector(".orbit-path.p2") }
  ];

  // Size the two orbits to the space available. Cards may drift a little past the column edge
  // into the page margin, but never off the screen.
  function layoutRings() {
    var w = orbit.clientWidth || 640, rect = orbit.getBoundingClientRect();
    var spare = Math.max(0, Math.min(80, window.innerWidth - rect.right - 16));
    var outer = Math.max(160, Math.min(320, w / 2 + spare - 96));
    rings[1].rx = outer; rings[1].ry = outer * 0.5;
    rings[0].rx = outer * 0.66; rings[0].ry = rings[0].rx * 0.56;
    rings.forEach(function (r) {
      r.path.style.width = r.rx * 2 + "px"; r.path.style.height = r.ry * 2 + "px";
      r.path.style.top = (scene.clientHeight * 0.45) + "px";
    });
  }

  function buildChips(stories) {
    chips.forEach(function (c) { c.el.remove(); });
    chips = []; rings[0].cards = []; rings[1].cards = [];
    stories.slice(0, 6).forEach(function (s, i) {
      var el = document.createElement("div");
      el.className = "chip-orbit";
      var title = cleanTitle(s.title, s.source_name);
      el.title = title;
      el.innerHTML = '<span class="t">' + esc(title) + '</span><span class="points">' + signed(s.points) + "</span>" +
        '<span class="s"><span class="tone ' + esc(s.tone) + '">' + esc(s.tone) + "</span><span>" + esc(s.source_name) + "</span></span>";
      el.addEventListener("mouseenter", function () { paused = true; el.classList.add("hover"); });
      el.addEventListener("mouseleave", function () { paused = false; el.classList.remove("hover"); });
      scene.appendChild(el);
      var ring = rings[i % 2];
      var chip = { el: el, ring: ring };
      ring.cards.push(chip);
      chips.push(chip);
    });
    rings.forEach(function (r) {
      r.cards.forEach(function (c, k) { c.base = (k / r.cards.length) * Math.PI * 2 + (r === rings[1] ? 0.6 : 0); });
    });
  }

  var t0 = performance.now(), last = t0, elapsed = 0;
  function place(now) {
    var cx = scene.clientWidth / 2, cy = scene.clientHeight * 0.45;
    chips.forEach(function (c) {
      var a = c.base + elapsed * c.ring.speed;
      var depth = Math.sin(a);                      // -1 = far behind the orb, +1 = right in front
      var near = (depth + 1) / 2;
      var w = c.el.offsetWidth, h = c.el.offsetHeight;
      var x = cx + c.ring.rx * Math.cos(a) - w / 2;
      var y = cy + c.ring.ry * depth - h / 2;
      var hover = c.el.classList.contains("hover");
      var scale = hover ? 1.08 : 0.74 + 0.26 * near;
      c.el.style.transform = "translate3d(" + x.toFixed(1) + "px," + y.toFixed(1) + "px,0) scale(" + scale.toFixed(3) + ")";
      c.el.style.opacity = hover ? 1 : (0.38 + 0.62 * near).toFixed(3);
      c.el.style.zIndex = hover ? 99 : (depth > 0 ? 60 : 40) + Math.round(depth * 9);
      c.el.style.filter = depth < -0.35 && !hover ? "blur(" + ((-depth - 0.35) * 2.2).toFixed(2) + "px)" : "none";
    });
  }
  function tick(now) {
    if (!paused) elapsed += now - last;
    last = now;
    place(now);
    if (visible && !calm) requestAnimationFrame(tick);
  }

  // The whole scene leans gently toward the mouse.
  if (!calm) {
    orbit.addEventListener("mousemove", function (e) {
      var r = orbit.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
      scene.style.transform = "rotateX(" + (-y * 8).toFixed(2) + "deg) rotateY(" + (x * 12).toFixed(2) + "deg)";
    });
    orbit.addEventListener("mouseleave", function () { scene.style.transform = "rotateX(6deg)"; });
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (en) {
        var was = visible; visible = en[0].isIntersecting;
        if (visible && !was) { last = performance.now(); requestAnimationFrame(tick); }
      }).observe(orbit);
    }
  }

  function countUp(target) {
    var el = $("orb-figure");
    if (target == null) { el.textContent = "--"; return; }
    if (calm) { el.textContent = target; return; }
    var start = null;
    requestAnimationFrame(function step(t) {
      start = start || t;
      var p = Math.min((t - start) / 1400, 1);
      el.textContent = Math.round(target * (1 - Math.pow(1 - p, 3)));
      if (p < 1) requestAnimationFrame(step);
    });
  }

  function render(data, live) {
    var stories = data.statement || [];
    $("orb-who").textContent = data.subject_name;
    $("orb-band").textContent = data.band || "No stories yet";
    $("orb").setAttribute("aria-label", "Standing " + (data.score == null ? "not available" : data.score + " out of 100") + ", " + (data.band || "") + ", " + data.subject_name);
    $("orbit-note").textContent = live
      ? data.subject_name + ", live from the Sterling database. Showing the latest " + Math.min(6, stories.length) + " of the " + data.stories_in_score + " stories behind this standing."
      : "Example data. Start the Sterling server to see live stories.";
    $("orbit-list").innerHTML = stories.map(function (s) {
      return "<li>" + esc(cleanTitle(s.title, s.source_name)) + ", " + esc(s.tone) + ", " + signed(s.points) + " points</li>";
    }).join("");
    layoutRings();
    buildChips(stories);
    countUp(data.score);
    last = performance.now();
    if (calm) place(last); else requestAnimationFrame(tick);
  }
  window.addEventListener("resize", function () { layoutRings(); if (calm) place(performance.now()); });

  if (location.protocol === "file:") {
    render(EXAMPLE, false);
  } else {
    fetch("/api/public/summary")
      .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
      .then(function (d) { render(d, true); })
      .catch(function () { render(EXAMPLE, false); });
  }

  // ------------------------------------------------------------------ early access form
  var form = $("access-form"), msg = $("access-message");
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var fd = new FormData(form);
    var payload = { name: (fd.get("name") || "").trim(), email: (fd.get("email") || "").trim(), note: (fd.get("note") || "").trim() };
    msg.className = "form-message";
    if (!payload.name || payload.email.indexOf("@") < 1) {
      msg.className = "form-message error";
      msg.textContent = "Enter your full name and a work email address.";
      return;
    }
    if (location.protocol === "file:") {
      msg.className = "form-message error";
      msg.textContent = "The form needs the Sterling server. Start it, then open http://127.0.0.1:8000.";
      return;
    }
    msg.textContent = "Sending your request...";
    fetch("/api/access-requests", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        msg.className = "form-message " + (res.ok ? "success" : "error");
        msg.textContent = res.ok ? res.j.message : (res.j.error || "The request was not saved. Try again.");
        if (res.ok) form.reset();
      })
      .catch(function () {
        msg.className = "form-message error";
        msg.textContent = "The Sterling server isn't responding. Check that its window is still open.";
      });
  });

  // ------------------------------------------------------------------ draft legal notes
  [].forEach.call(document.querySelectorAll("[data-dialog]"), function (b) {
    b.addEventListener("click", function () {
      var d = $(b.getAttribute("data-dialog"));
      if (d && d.showModal) d.showModal();
    });
  });
})();
