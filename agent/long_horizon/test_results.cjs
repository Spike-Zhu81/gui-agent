'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { play, verify } = require('./verify.cjs');
const { tasks } = require('./tasks.cjs');
const training = require('./results/v5_training.json');
const records = require('./results/episodes.json');

test('recompute the paired comparison and three disjoint workflow groups', () => {
  const { pairs, pairedSteps } = verify();
  assert.equal(pairs.length, 30);
  assert.equal(pairedSteps.length, 150);
  for (const model of ['base', 'v5']) {
    const hits = ['a', 'b', 'c'].map(group =>
      pairedSteps.filter(p => p.id.startsWith(group) && p[model].hit).length);
    assert.deepEqual(hits, model === 'base' ? [22, 27, 32] : [36, 29, 35]);
  }
  const c03 = pairs.find(p => p.t.id === 'c03');
  assert.equal(c03.v5.steps[13].label, 'Back');
  assert.equal(c03.v5.steps[15].repeated, true);
});

test('reject invalid clicks, truncated attempts and inconsistent method counts', () => {
  const t = tasks[0], first = records[0];
  assert.throws(() => play(t, { ...first, actions: [-1], method: 'F' }));
  assert.throws(() => play(t, { ...first, actions: [0], method: 'F' }), /incomplete trial/);
  assert.throws(() => play(t, { ...first, method: 'Z' }));
});

test('training and validation use different denominators', () => {
  assert.equal(Object.values(training.samples).reduce((a, b) => a + b), 3035);
  for (const split of [training.before, training.after]) {
    assert.equal(Object.values(split).reduce((n, x) => n + x.n, 0), 645);
    const { commit } = split;
    assert.equal(commit.rejected_bad + commit.allowed_good, commit.correct);
    assert.equal(commit.n, 96);
  }
});
