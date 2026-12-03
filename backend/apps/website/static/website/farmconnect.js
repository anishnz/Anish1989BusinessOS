/* FarmConnect landing page slider: buttons, dots, arrow keys, swipe (scroll-snap), auto-advance every 6 s that pauses
   on hover and focus, a Pause/Play button, and no automatic motion when the visitor prefers reduced motion. */
(function () {
  "use strict";
  var root = document.querySelector("[data-slider]");
  if (!root) return;
  document.documentElement.classList.add("js");

  var track = root.querySelector(".slides");
  var slides = Array.prototype.slice.call(track.querySelectorAll(".slide"));
  var dots = Array.prototype.slice.call(root.querySelectorAll("[data-dot]"));
  var toggle = root.querySelector("[data-toggle]");
  var reduce = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  var DELAY = 6000;
  var current = 0, timer = null, stopped = reduce.matches, hovering = false, focused = false, scrollWait = null;

  function show(i, smooth) {
    current = (i + slides.length) % slides.length;
    track.scrollTo({ left: current * track.clientWidth, behavior: smooth && !reduce.matches ? "smooth" : "auto" });
    mark();
    schedule();
  }

  function mark() {
    dots.forEach(function (d, i) {
      if (i === current) d.setAttribute("aria-current", "true"); else d.removeAttribute("aria-current");
    });
  }

  function playing() { return !stopped && !hovering && !focused && document.visibilityState !== "hidden"; }

  function schedule() {
    clearTimeout(timer);
    if (playing()) timer = setTimeout(function () { show(current + 1, true); }, DELAY);
  }

  function setStopped(value) {
    stopped = value;
    toggle.textContent = stopped ? "Play" : "Pause";
    toggle.setAttribute("aria-label", stopped ? "Play the slides" : "Pause the slides");
    track.setAttribute("aria-live", stopped ? "polite" : "off");
    schedule();
  }

  root.querySelector("[data-prev]").addEventListener("click", function () { show(current - 1, true); });
  root.querySelector("[data-next]").addEventListener("click", function () { show(current + 1, true); });
  dots.forEach(function (d) { d.addEventListener("click", function () { show(Number(d.getAttribute("data-dot")), true); }); });
  toggle.addEventListener("click", function () { setStopped(!stopped); });

  root.addEventListener("keydown", function (e) {
    if (e.key === "ArrowLeft") { e.preventDefault(); show(current - 1, true); }
    else if (e.key === "ArrowRight") { e.preventDefault(); show(current + 1, true); }
  });
  root.addEventListener("mouseenter", function () { hovering = true; schedule(); });
  root.addEventListener("mouseleave", function () { hovering = false; schedule(); });
  root.addEventListener("focusin", function () { focused = true; schedule(); });
  root.addEventListener("focusout", function (e) { if (!root.contains(e.relatedTarget)) { focused = false; schedule(); } });
  document.addEventListener("visibilitychange", schedule);

  // Swiping (scroll-snap) moves the slides too: keep the dots in step and restart the 6 s wait.
  track.addEventListener("scroll", function () {
    clearTimeout(scrollWait);
    scrollWait = setTimeout(function () {
      var i = Math.round(track.scrollLeft / Math.max(1, track.clientWidth));
      if (i !== current) { current = i; mark(); schedule(); }
    }, 120);
  }, { passive: true });
  window.addEventListener("resize", function () { track.scrollTo({ left: current * track.clientWidth, behavior: "auto" }); });

  var onMotion = function () { if (reduce.matches) setStopped(true); };
  if (reduce.addEventListener) reduce.addEventListener("change", onMotion);

  setStopped(stopped);
})();
