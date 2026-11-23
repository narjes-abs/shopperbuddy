// Onboarding carousel: pure functions first, then a thin DOM part. Tests: tests/js/carousel.test.js
// Written without a "<" sign: the page's sanitizer drops an inline script that holds one.
(function (root) {
  'use strict';

  var INTERVAL_MS = 5000;
  var SWIPE_MIN_PX = 40;

  // The slide after `index` when moving `step` (+1 or -1), wrapping around.
  function nextIndex(index, count, step) {
    return (((index + step) % count) + count) % count;
  }

  // dx = finger end minus finger start. A swipe left (negative) goes forward, right goes back.
  function swipeStep(dx) {
    if (Math.abs(dx) >= SWIPE_MIN_PX) return dx > 0 ? -1 : 1;
    return 0;
  }

  // The timer. `pause(reason)` stops it while any reason is held; `resume(reason)` lets go of one.
  function createCarousel(options) {
    var count = options.count;
    var intervalMs = options.intervalMs || INTERVAL_MS;
    var reducedMotion = !!options.reducedMotion;
    var onChange = options.onChange || function () {};
    var isAlive = options.isAlive || function () { return true; };
    var holds = {};
    var held = 0;
    var timer = null;
    var index = 0;

    function stop() {
      if (timer !== null) clearTimeout(timer);
      timer = null;
    }
    function schedule() {
      stop();
      if (reducedMotion || held > 0) return;
      timer = setTimeout(function () {
        timer = null;
        if (!isAlive()) return;
        move(1);
      }, intervalMs);
    }
    function move(step) {
      index = nextIndex(index, count, step);
      onChange(index);
      schedule();
    }
    function go(target) {
      move(target - index);
    }
    function pause(reason) {
      if (!holds[reason]) { holds[reason] = true; held += 1; }
      stop();
    }
    function resume(reason) {
      if (holds[reason]) { holds[reason] = false; held -= 1; }
      if (held === 0) schedule();
    }
    return {
      start: schedule, move: move, go: go, pause: pause, resume: resume,
      get index() { return index; },
    };
  }

  function mount(doc, win) {
    var el = doc.querySelector('[data-sb-carousel]');
    if (!el) return false;
    if (el.__sbCarousel) return true;
    var track = el.querySelector('.sb-onb__track');
    var slides = el.querySelectorAll('.sb-onb__slide');
    var dots = el.querySelectorAll('.sb-onb__dot');
    var reduced = !!(win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)').matches);
    function show(i) {
      track.style.transform = 'translateX(' + (-100 * i) + '%)';
      for (var s = 0; s !== slides.length; s += 1) {
        slides[s].setAttribute('aria-hidden', s === i ? 'false' : 'true');
        if (dots[s]) dots[s].setAttribute('aria-current', s === i ? 'true' : 'false');
      }
    }
    var car = createCarousel({
      count: slides.length, intervalMs: INTERVAL_MS, reducedMotion: reduced, onChange: show,
      isAlive: function () { return el.isConnected; },
    });
    el.__sbCarousel = car;
    show(0);
    var startX = 0;
    el.addEventListener('touchstart', function (e) {
      car.pause('touch');
      startX = e.touches[0].clientX;
    }, { passive: true });
    el.addEventListener('touchend', function (e) {
      var step = swipeStep(e.changedTouches[0].clientX - startX);
      if (step !== 0) car.move(step);
    }, { passive: true });
    el.addEventListener('focusin', function () { car.pause('focus'); });
    el.addEventListener('focusout', function () { car.resume('focus'); });
    el.addEventListener('mouseenter', function () { car.pause('hover'); });
    el.addEventListener('mouseleave', function () { car.resume('hover'); });
    el.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowRight') car.move(1);
      if (e.key === 'ArrowLeft') car.move(-1);
    });
    for (var d = 0; d !== dots.length; d += 1) {
      dots[d].addEventListener('click', (function (target) { return function () { car.go(target); }; })(d));
    }
    car.start();
    return true;
  }

  // The element may arrive a moment after the script: look a few times.
  function install(doc, win) {
    var tries = 0;
    (function look() {
      if (mount(doc, win) || tries >= 30) return;
      tries += 1;
      setTimeout(look, 100);
    })();
  }

  var exported = {
    nextIndex: nextIndex, swipeStep: swipeStep, createCarousel: createCarousel, mount: mount, install: install,
    INTERVAL_MS: INTERVAL_MS, SWIPE_MIN_PX: SWIPE_MIN_PX,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  else { root.SbCarousel = exported; install(root.document, root); }
})(typeof window !== 'undefined' ? window : this);
