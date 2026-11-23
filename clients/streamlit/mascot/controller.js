/* Buddy controller: state names in, the shown state out. Part of the mascot module.
   The page only ever says which state applies now; this file decides how it plays:
   one-shot states queue and play to the end, then the looping base state comes back;
   Oops cuts in at once; Thinking turns into Searching after a quiet spell.
   No knowledge of the API or its stream lives here.
   Keep "<" out of this file (write \x3c): the page's HTML sanitizer drops any inline
   script whose text holds "<" followed by a letter or "/". */
(function (root) {
  'use strict';

  var STATES = ['greet', 'idle', 'sleep', 'listening', 'thinking', 'searching', 'talking',
    'asking', 'comparing', 'overbudget', 'deal', 'saved', 'celebrate', 'oops'];

  function createController(opts) {
    var oneShotMs = opts.oneShotMs;
    var c = { base: 'idle', current: null, playing: null, queue: [] };
    var playTimer = null, searchTimer = null, sleepTimer = null;
    // Typing only cues Listening while Buddy waits; it never cuts into an answer.
    var CAN_LISTEN = ['idle', 'sleep', 'listening', 'asking', 'oops'];

    function show(state) {
      if (c.current === state) return;
      c.current = state;
      api.current = state;
      clearTimeout(sleepTimer);
      if (state === 'idle') {
        sleepTimer = setTimeout(function () { if (!c.playing && c.base === 'idle') hold('sleep'); }, opts.sleepAfterMs);
      }
      opts.onState(state);
    }
    function wake() {
      if (c.current !== 'sleep') return;
      c.base = 'idle';
      set('greet');
    }
    function typing(hasText) {
      if (hasText) {
        if (CAN_LISTEN.indexOf(c.base) < 0) return;
        wake();
        hold('listening');
      } else if (c.base === 'listening') {
        hold('idle');
      }
    }
    function next() {
      playTimer = null;
      if (!c.queue.length) { c.playing = null; show(c.base); return; }
      c.playing = c.queue.shift();
      show(c.playing);
      playTimer = setTimeout(next, oneShotMs[c.playing]);
    }
    function hold(state) {
      c.base = state;
      if (!c.playing) show(state);
    }
    function set(name) {
      var state = STATES.indexOf(name) >= 0 ? name : 'idle';
      clearTimeout(searchTimer);
      if (Object.prototype.hasOwnProperty.call(oneShotMs, state)) {
        c.queue.push(state);
        if (!c.playing) next();
      } else if (state === 'oops') {
        clearTimeout(playTimer);
        c.queue = []; c.playing = null;
        hold('oops');
      } else {
        hold(state);
        if (state === 'thinking') {
          searchTimer = setTimeout(function () { if (c.base === 'thinking') hold('searching'); }, opts.searchAfterMs);
        }
      }
    }
    function stop() {
      clearTimeout(playTimer); clearTimeout(searchTimer); clearTimeout(sleepTimer);
      c.queue = []; c.playing = null;
    }
    var api = {
      set: set, wake: wake, typing: typing, stop: stop, current: null, base: function () { return c.base; },
    };
    return api;
  }

  /* Each feed carries the whole turn so far, because the page may render only the
     last of several quick updates. Apply only the states not applied yet. */
  function createTurnApplier(ctl) {
    var turn = null, applied = 0;
    return function (turnId, states) {
      if (turnId !== turn) { turn = turnId; applied = 0; }
      for (; applied < states.length; applied++) ctl.set(states[applied]);
    };
  }

  /* Page binding: keeps every live inline copy (svg.buddy[data-buddy-live]) and the avatar
     images marked live in the controller's state, and says each change once
     in a polite live region. Installed once per page; reruns keep it. */
  var IMG_PREFIX = 'data:image/svg+xml;utf8,';

  function restyleSvg(text, state, badge) {
    return text.replace(/class="buddy buddy--[a-z]+"/, 'class="buddy buddy--' + state + '"')
      .replace(/(\x3ctext class="buddy-plus-text"[^>]*>)[^\x3c]*(\x3c\/text>)/, function (_, a, b) { return a + escapeXml(badge) + b; });
  }
  /* The new src for an avatar image in `state`, or null when the image is not live:
     only the reply being streamed is marked (data-buddy-live); older replies keep the
     state they ended in. */
  function restyleImage(src, state, badge) {
    if (String(src).indexOf(IMG_PREFIX) !== 0) return null;
    var svgText = decodeURIComponent(src.slice(IMG_PREFIX.length));
    if (svgText.indexOf('data-buddy-live') < 0) return null;
    return IMG_PREFIX + encodeURIComponent(restyleSvg(svgText, state, badge));
  }

  function install(win, cfg) {
    if (win.__buddy) return win.__buddy;
    var doc = win.document;
    var badge = '';
    var region = doc.createElement('div');
    region.setAttribute('aria-live', 'polite');
    region.setAttribute('style', 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap');
    doc.body.appendChild(region);

    function paint(state) {
      doc.querySelectorAll('svg.buddy[data-buddy-live]').forEach(function (svg) {
        var cls = svg.getAttribute('class').replace(/\bbuddy--[a-z]+\b/, 'buddy--' + state);
        if (cls !== svg.getAttribute('class')) svg.setAttribute('class', cls);
        if (svg.hasAttribute('aria-label')) svg.setAttribute('aria-label', cfg.labels[state]);
        var t = svg.querySelector('.buddy-plus-text');
        if (t && t.textContent !== badge) t.textContent = badge;
      });
      doc.querySelectorAll('[data-testid="stChatMessageAvatarImage"]').forEach(function (img) {
        var src = restyleImage(img.src, state, badge);
        if (src !== null && src !== img.src) img.src = src;
      });
    }
    var lastSaid = null;
    var ctl = createController({
      oneShotMs: cfg.oneShotMs, searchAfterMs: cfg.searchAfterMs, sleepAfterMs: cfg.sleepAfterMs,
      onState: function (state) {
        paint(state);
        if (state !== lastSaid) { lastSaid = state; region.textContent = cfg.labels[state]; }
      },
    });
    // Streamlit re-mounts parts of the page on reruns; put the current state back on them.
    var pending = false;
    new win.MutationObserver(function () {
      if (pending || !ctl.current) return;
      pending = true;
      win.requestAnimationFrame(function () { pending = false; paint(ctl.current); });
    }).observe(doc.body, { childList: true, subtree: true });

    // Client cues: typing in the chat input listens; any key or tap wakes a sleeping pig.
    doc.addEventListener('input', function (e) {
      var el = e.target;
      if (el && el.closest && el.closest('[data-testid="stChatInput"]')) ctl.typing(String(el.value || '').trim() !== '');
    }, true);
    ['keydown', 'pointerdown', 'click'].forEach(function (type) {
      doc.addEventListener(type, function () { ctl.wake(); }, true);
    });
    var applyTurn = createTurnApplier(ctl);
    win.__buddy = {
      set: function (states) { states.forEach(function (s) { ctl.set(s); }); },
      feed: function (turnId, states, badgeText) {
        if (typeof badgeText === 'string') badge = badgeText;
        applyTurn(turnId, states);
      },
      controller: ctl,
    };
    return win.__buddy;
  }

  function escapeXml(s) {
    return String(s).replace(/&/g, '&amp;').replace(/\x3c/g, '&lt;').replace(/>/g, '&gt;');
  }

  var exported = {
    createController: createController, createTurnApplier: createTurnApplier, restyleImage: restyleImage,
    install: install, STATES: STATES,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  else root.BuddyMascot = exported;
})(typeof window !== 'undefined' ? window : this);
