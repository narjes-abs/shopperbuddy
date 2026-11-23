// Buddy controller: state names in, shown state out. Run: node --test tests/js/
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const { createController, createTurnApplier, restyleImage } = require(path.join(__dirname, '../../clients/streamlit/mascot/controller.js'));

const ONE_SHOT_MS = { greet: 2400, comparing: 3600, overbudget: 1800, deal: 2200, saved: 2600, celebrate: 3200 };

function setup(t, initial) {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const shown = [];
  const ctl = createController({
    onState: (s) => shown.push(s), oneShotMs: ONE_SHOT_MS, searchAfterMs: 1200, sleepAfterMs: 60000,
  });
  if (initial) ctl.set(initial);
  return { ctl, shown, tick: (ms) => t.mock.timers.tick(ms) };
}

test('thinking turns into searching after 1200 ms of silence', (t) => {
  const { ctl, tick } = setup(t, 'idle');
  ctl.set('thinking');
  tick(1199);
  assert.strictEqual(ctl.current, 'thinking');
  tick(1);
  assert.strictEqual(ctl.current, 'searching');
});

test('any new state before 1200 ms cancels the searching fallback', (t) => {
  const { ctl, tick } = setup(t, 'idle');
  ctl.set('thinking');
  tick(500);
  ctl.set('talking');
  tick(2000);
  assert.strictEqual(ctl.current, 'talking');
});

test('one-shots queue, play to the end, then the looping base comes back', (t) => {
  const { ctl, shown, tick } = setup(t, 'searching');
  ctl.set('comparing');
  ctl.set('overbudget');
  ctl.set('talking'); // arrives during the queue: waits
  assert.strictEqual(ctl.current, 'comparing');
  tick(3599);
  assert.strictEqual(ctl.current, 'comparing');
  tick(1);
  assert.strictEqual(ctl.current, 'overbudget');
  tick(1800);
  assert.strictEqual(ctl.current, 'talking');
  assert.deepStrictEqual(shown.slice(-3), ['comparing', 'overbudget', 'talking']);
});

test('deal, saved and celebrate play in order', (t) => {
  const { ctl, shown, tick } = setup(t, 'searching');
  ['deal', 'saved', 'celebrate'].forEach((s) => ctl.set(s));
  [2200, 2600, 3200].forEach(tick); // the mock clock fires one queued step per tick
  assert.deepStrictEqual(shown.slice(-4), ['deal', 'saved', 'celebrate', 'searching']);
});

test('oops shows at once and empties the queue', (t) => {
  const { ctl, tick } = setup(t, 'searching');
  ctl.set('deal');
  ctl.set('saved');
  tick(100);
  ctl.set('oops');
  assert.strictEqual(ctl.current, 'oops');
  tick(10000);
  assert.strictEqual(ctl.current, 'oops');
});

test('unknown names fall back to idle', (t) => {
  const { ctl } = setup(t, 'talking');
  ctl.set('bogus');
  assert.strictEqual(ctl.current, 'idle');
});

test('a turn feed that skipped steps still plays every state once, in order', (t) => {
  const { ctl, shown, tick } = setup(t, 'idle');
  const apply = createTurnApplier(ctl);
  apply(1, ['thinking']);
  // the page only rendered the last feed of a fast turn: the missed states replay
  apply(1, ['thinking', 'searching', 'deal', 'saved', 'talking', 'idle']);
  apply(1, ['thinking', 'searching', 'deal', 'saved', 'talking', 'idle']); // a re-render: nothing new
  [2200, 2600].forEach(tick);
  assert.deepStrictEqual(shown, ['idle', 'thinking', 'searching', 'deal', 'saved', 'idle']);
  apply(2, ['thinking']); // a new turn starts from its first state
  assert.strictEqual(ctl.current, 'thinking');
});

test('idle for 60 s with no input falls asleep', (t) => {
  const { ctl, tick } = setup(t, 'idle');
  tick(59999);
  assert.strictEqual(ctl.current, 'idle');
  tick(1);
  assert.strictEqual(ctl.current, 'sleep');
});

test('leaving idle cancels the sleep timer', (t) => {
  const { ctl, tick } = setup(t, 'idle');
  tick(30000);
  ctl.set('talking');
  tick(60000);
  assert.strictEqual(ctl.current, 'talking');
});

test('waking from sleep greets, then goes idle', (t) => {
  const { ctl, tick } = setup(t, 'idle');
  tick(60000);
  ctl.wake();
  assert.strictEqual(ctl.current, 'greet');
  tick(2400);
  assert.strictEqual(ctl.current, 'idle');
  ctl.wake(); // awake already: nothing happens
  assert.strictEqual(ctl.current, 'idle');
});

test('typing listens, clearing the input goes back to idle', (t) => {
  const { ctl } = setup(t, 'idle');
  ctl.typing(true);
  assert.strictEqual(ctl.current, 'listening');
  ctl.typing(false);
  assert.strictEqual(ctl.current, 'idle');
});

test('typing does not interrupt an answer, and typing while asleep wakes first', (t) => {
  const { ctl, tick } = setup(t, 'talking');
  ctl.typing(true);
  assert.strictEqual(ctl.current, 'talking');
  ctl.set('idle');
  tick(60000);
  ctl.typing(true);
  assert.strictEqual(ctl.current, 'greet');
  tick(2400);
  assert.strictEqual(ctl.current, 'listening');
});

test('stop clears every timer', (t) => {
  const { ctl, shown, tick } = setup(t, 'idle');
  ctl.set('deal');
  ctl.stop();
  tick(70000);
  assert.deepStrictEqual(shown, ['idle', 'deal']);
});

test('only an avatar image marked live is repainted', () => {
  const prefix = 'data:image/svg+xml;utf8,';
  const svg = (live) => '<svg class="buddy buddy--thinking"' + (live ? ' data-buddy-live=""' : '') + '><text class="buddy-plus-text"></text></svg>';
  const live = restyleImage(prefix + encodeURIComponent(svg(true)), 'deal', '+€5');
  assert.match(decodeURIComponent(live), /class="buddy buddy--deal"/);
  assert.match(decodeURIComponent(live), />\+€5</);
  const old = prefix + encodeURIComponent(svg(false));
  assert.strictEqual(restyleImage(old, 'deal', ''), null);
  assert.strictEqual(restyleImage('https://example.com/a.png', 'deal', ''), null);
});

test('the same state twice is shown once', (t) => {
  const { ctl, shown } = setup(t, 'idle');
  ctl.set('talking');
  ctl.set('talking');
  assert.deepStrictEqual(shown, ['idle', 'talking']);
});
