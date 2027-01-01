'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { tasks, validate, order } = require('./tasks.cjs');
const probes = require('./probes.cjs');
const { input } = require('./web.cjs');

test('30 frozen workflows reach their declared lower bounds in 686 reference actions', () => {
  const refs = validate();
  assert.equal(refs.map(r => r.id).join(' '),
    'a01 b04 c07 a04 b07 c10 a07 b10 c03 a10 b03 c06 a03 b06 c09 ' +
    'a06 b09 c02 a09 b02 c05 a02 b05 c08 a05 b08 c01 a08 b01 c04');
  assert.equal(refs.reduce((n, r) => n + r.ref.length, 0), 686);
  for (const [i, r] of refs.entries()) {
    assert.equal(r.ref.length, r.min);
    assert.deepEqual(order(i), i % 2 === 0 ? ['base', 'v5'] : ['v5', 'base']);
  }
});

test('a terminal receipt with one wrong or missing entry fails every grader', () => {
  for (const t of tasks) {
    let s = t.init();
    for (let i = 0; i < t.min; i++) s = t.move(s, t.oracle(s)[0]);
    assert(t.grade(s).ok, t.id);
    if (s.ledger) s.ledger[0][1] = 'Invalid';
    else if (s.pins) s.pins.pop();
    else if (s.logs) delete s.logs[Object.keys(s.logs)[0]];
    else if (s.links) delete s.links[Object.keys(s.links)[0]];
    else if (s.saved) s.last = s.first;
    else s.v[0] = 'Invalid';
    const result = t.grade(s);
    assert(result.done && !result.ok && result.progress < 1, t.id);
  }
});

test('sealing an empty ledger is a reachable terminal failure', () => {
  const t = tasks.find(t => t.id === 'b04');
  let s = t.init();
  for (const label of ['Review ledger', 'Seal report']) {
    const index = t.view(s).actions.indexOf(label);
    assert(index >= 0);
    s = t.move(s, index);
  }
  assert(t.grade(s).done);
  assert(!t.grade(s).ok);
  assert.equal(t.grade(s).progress, 0);
});

test('150 next-action probes certify 174 continuations, including 14 multi-answer states', () => {
  const rows = probes(); // Also checks every accepted action has a shortest continuation.
  assert.equal(rows.length, 150);
  assert.equal(rows.reduce((n, x) => n + x.options.length, 0), 598);
  assert.equal(rows.reduce((n, x) => n + x.valid.length, 0), 174);
  assert.equal(rows.filter(x => x.valid.length > 1).length, 14);
  assert(rows.every(x => x.valid.length < x.options.length));
  for (const t of tasks) {
    const steps = rows.filter(x => x.id === t.id).map(x => x.step);
    assert.deepEqual(steps, [1, 3, 5, 7, 9].map(f => Math.floor(f * t.min / 10) + 1));
  }
});

test('planner input includes bounded visible history and excludes scoring and geometry', () => {
  const history = ['a', 'b', 'c', 'a', 'b', 'b'].map((page, i) => ({
    page, label: String(i), text: 'visible ' + i, valid: [1]
  }));
  const view = {
    title: 'Application', page: 'Home', text: 'Current',
    controls: [{ label: 'Go', rect: [10, 10, 40, 20] }], grade: true, ref: [0]
  };
  assert.deepEqual(input('Test', view, history), {
    goal: 'Test',
    text: 'Visible: Application / Home\nCurrent\nPrevious pages (newest first):\n' +
      'b | visible 5 | clicked 5\na | visible 3 | clicked 3\nc | visible 2 | clicked 2',
    history: ['1', '2', '3', '4', '5'],
    controls: [{ kind: 'button', label: 'Go', value: '' }]
  });
});
