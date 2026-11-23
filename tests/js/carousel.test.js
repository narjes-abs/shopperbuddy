// Onboarding carousel: pure functions and the timer. Run: node --test tests/js/
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');
const { nextIndex, swipeStep, createCarousel } = require(path.join(__dirname, '../../clients/streamlit/onboarding/carousel.js'));

function setup(t, options) {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const shown = [];
  const car = createCarousel(Object.assign({ count: 3, intervalMs: 5000, onChange: (i) => shown.push(i) }, options));
  car.start();
  return { car, shown, tick: (ms) => t.mock.timers.tick(ms) };
}

test('nextIndex wraps forward and back', () => {
  assert.strictEqual(nextIndex(2, 3, +1), 0);
  assert.strictEqual(nextIndex(0, 3, -1), 2);
  assert.strictEqual(nextIndex(0, 3, +1), 1);
  assert.strictEqual(nextIndex(1, 3, -1), 0);
  assert.strictEqual(nextIndex(0, 3, 0), 0);
  assert.strictEqual(nextIndex(0, 1, +1), 0);
});

test('a swipe of 60 px left moves forward, right moves back, 10 px moves nothing', () => {
  assert.strictEqual(swipeStep(-60), 1);
  assert.strictEqual(swipeStep(60), -1);
  assert.strictEqual(swipeStep(-10), 0);
  assert.strictEqual(swipeStep(10), 0);
  assert.strictEqual(swipeStep(0), 0);
});

test('the swipe threshold is 40 px: 39 does nothing, 40 moves', () => {
  assert.strictEqual(swipeStep(-39), 0);
  assert.strictEqual(swipeStep(39), 0);
  assert.strictEqual(swipeStep(-40), 1);
  assert.strictEqual(swipeStep(40), -1);
});

test('advances after 5000 ms and not before, then every 5000 ms, wrapping', (t) => {
  const { car, shown, tick } = setup(t);
  tick(4999);
  assert.deepStrictEqual(shown, []);
  tick(1);
  assert.deepStrictEqual(shown, [1]);
  tick(5000);
  tick(5000);
  assert.deepStrictEqual(shown, [1, 2, 0]);
  assert.strictEqual(car.index, 0);
});

test('a touch pauses it for good and a swipe still moves it', (t) => {
  const { car, shown, tick } = setup(t);
  tick(3000);
  car.pause('touch');
  tick(60000);
  assert.deepStrictEqual(shown, []);
  car.move(1);
  tick(60000);
  assert.deepStrictEqual(shown, [1]);
});

test('focus pauses and blur resumes with a full interval', (t) => {
  const { car, shown, tick } = setup(t);
  tick(4000);
  car.pause('focus');
  tick(20000);
  assert.deepStrictEqual(shown, []);
  car.resume('focus');
  tick(4999);
  assert.deepStrictEqual(shown, []);
  tick(1);
  assert.deepStrictEqual(shown, [1]);
});

test('a second pause reason keeps it paused when the first ends', (t) => {
  const { car, shown, tick } = setup(t);
  car.pause('touch');
  car.pause('focus');
  car.resume('focus');
  tick(30000);
  assert.deepStrictEqual(shown, []);
});

test('with reduced motion it never advances by itself', (t) => {
  const { car, shown, tick } = setup(t, { reducedMotion: true });
  tick(600000);
  assert.deepStrictEqual(shown, []);
  car.resume('focus');
  tick(600000);
  assert.deepStrictEqual(shown, []);
  car.move(1);
  assert.deepStrictEqual(shown, [1]);
});

test('a move restarts the 5000 ms wait', (t) => {
  const { car, shown, tick } = setup(t);
  tick(4000);
  car.move(-1);
  assert.deepStrictEqual(shown, [2]);
  tick(4999);
  assert.deepStrictEqual(shown, [2]);
  tick(1);
  assert.deepStrictEqual(shown, [2, 0]);
});

test('it stops for good when the page no longer holds the carousel', (t) => {
  let alive = true;
  const { shown, tick } = setup(t, { isAlive: () => alive });
  tick(5000);
  alive = false;
  tick(60000);
  assert.deepStrictEqual(shown, [1]);
});
