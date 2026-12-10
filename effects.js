// Sterling visual effects, shared by every page:
//   1. a 3D starfield drawn on a canvas behind the page (stars drift toward you, shift with the mouse)
//   2. cards marked data-tilt lean toward the mouse with a soft light glare
//   3. elements marked .reveal fade up when they scroll into view
// Everything turns itself off for people who ask their device for reduced motion.
(function () {
  "use strict";
  var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var finePointer = window.matchMedia && window.matchMedia("(hover: hover)").matches;

  // ---------- 1. Starfield ----------
  var canvas = document.getElementById("stars");
  if (canvas && canvas.getContext) {
    var ctx = canvas.getContext("2d"), stars = [], W = 0, H = 0, DPR = Math.min(window.devicePixelRatio || 1, 2);
    var mx = 0, my = 0, tx = 0, ty = 0;
    var tints = ["255,255,255", "196,181,253", "165,243,252", "199,210,254"];
    var resize = function () {
      W = canvas.clientWidth; H = canvas.clientHeight;
      canvas.width = W * DPR; canvas.height = H * DPR;
      ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    };
    var spawn = function (far) {
      return { x: (Math.random() - 0.5) * 2, y: (Math.random() - 0.5) * 2, z: far ? 1 : Math.random() * 0.9 + 0.1,
               tint: tints[(Math.random() * tints.length) | 0], tw: Math.random() * 6.28 };
    };
    resize();
    for (var i = 0; i < 170; i++) stars.push(spawn(false));
    window.addEventListener("resize", resize);
    window.addEventListener("mousemove", function (e) { tx = (e.clientX / W - 0.5); ty = (e.clientY / H - 0.5); }, { passive: true });

    var draw = function (t) {
      ctx.clearRect(0, 0, W, H);
      mx += (tx - mx) * 0.04; my += (ty - my) * 0.04;
      for (var k = 0; k < stars.length; k++) {
        var s = stars[k];
        if (!calm) { s.z -= 0.0006; if (s.z <= 0.02) { stars[k] = s = spawn(true); } }
        var px = W / 2 + (s.x / s.z) * W * 0.32 - mx * 40 * (1 - s.z);
        var py = H / 2 + (s.y / s.z) * H * 0.32 - my * 40 * (1 - s.z);
        if (px < -10 || px > W + 10 || py < -10 || py > H + 10) { if (!calm) stars[k] = spawn(true); continue; }
        var size = (1 - s.z) * 2.1 + 0.3;
        var alpha = (1 - s.z) * 0.9 * (calm ? 1 : 0.75 + 0.25 * Math.sin(t / 700 + s.tw));
        ctx.beginPath();
        ctx.fillStyle = "rgba(" + s.tint + "," + alpha.toFixed(3) + ")";
        ctx.arc(px, py, size, 0, 6.283);
        ctx.fill();
      }
      if (!calm && !document.hidden) requestAnimationFrame(draw);
    };
    requestAnimationFrame(draw);
    document.addEventListener("visibilitychange", function () { if (!document.hidden && !calm) requestAnimationFrame(draw); });
  }

  // ---------- 2. Tilt toward the mouse ----------
  function bindTilt(el) {
    if (el._tilt || calm || !finePointer) return;
    el._tilt = true;
    var glare = document.createElement("span");
    glare.className = "glare";
    el.appendChild(glare);
    var max = parseFloat(el.getAttribute("data-tilt")) || 7;
    el.addEventListener("mousemove", function (e) {
      var r = el.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
      el.style.transform = "perspective(1000px) rotateX(" + ((0.5 - y) * max).toFixed(2) + "deg) rotateY(" + ((x - 0.5) * max).toFixed(2) + "deg) translateY(-4px)";
      el.style.setProperty("--gx", (x * 100).toFixed(1) + "%");
      el.style.setProperty("--gy", (y * 100).toFixed(1) + "%");
    });
    el.addEventListener("mouseleave", function () { el.style.transform = ""; });
  }

  // ---------- 3. Reveal on scroll ----------
  var io = ("IntersectionObserver" in window) ? new IntersectionObserver(function (entries) {
    entries.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add("in"); io.unobserve(en.target); } });
  }, { threshold: 0.12 }) : null;

  function enhance(root) {
    [].forEach.call((root || document).querySelectorAll("[data-tilt]"), bindTilt);
    [].forEach.call((root || document).querySelectorAll(".reveal:not(.in)"), function (el) {
      if (io && !calm) io.observe(el); else el.classList.add("in");
    });
  }
  window.SterlingFX = { enhance: enhance };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { enhance(); });
  else enhance();
})();
