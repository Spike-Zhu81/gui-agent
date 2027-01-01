'use strict';
const assert = require('node:assert/strict');

// Interleave three groups in the original benchmark order. Alternate the first
// planner on each task so that each variant runs first five times per group.
const groups = ['a', 'b', 'c'].map(k => require('./sites/' + k + '.cjs'));
const tasks = Array.from({ length: 10 }, (_, i) =>
  groups.map((group, j) => group[(i * 3 + j * 3) % 10])
).flat();
const order = i => i % 2 ? ['v5', 'base'] : ['base', 'v5'];

function info({ id, title, zh, family, goal, min, bound }) {
  return { id, title, zh, family, goal, min, bound };
}

// Evaluator only. Each task supplies a structural lower bound (bound) and an
// executable witness attaining it. References are never planner observations.
function validate() {
  assert.equal(tasks.length, 30);
  for (const field of ['id', 'title', 'goal']) {
    assert.equal(new Set(tasks.map(t => t[field])).size, tasks.length, field);
  }
  return tasks.map(t => {
    assert(t.bound && t.min >= 20 && t.min <= 30, t.id);
    let state = t.init();
    const ref = [];
    for (let step = 0; step < t.min; step++) {
      const before = structuredClone(state);
      const { page, actions } = t.view(state);
      const [index] = t.oracle(state);
      const grade = t.grade(state);
      assert(!grade.done && !grade.ok && grade.progress >= 0 && grade.progress < 1, t.id);
      assert(actions[index] && actions.length <= 9, t.id);
      assert.equal(new Set(actions).size, actions.length, t.id);
      ref.push({ page, label: actions[index], index, options: actions.length });
      for (const candidate of actions.keys()) {
        const next = t.move(state, candidate);
        assert.deepEqual(state, before, t.id);
        if (step < t.min - 1) assert(!t.grade(next).ok, t.id);
      }
      state = t.move(state, index);
    }
    const final = t.grade(state);
    assert(final.done && final.ok && final.progress === 1, t.id);
    assert.deepEqual(t.view(state).actions, [], t.id);
    return { ...info(t), ref };
  });
}

module.exports = { tasks, order, info, validate };
