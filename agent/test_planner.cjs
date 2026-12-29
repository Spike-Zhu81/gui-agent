'use strict';

const assert = require('node:assert/strict');
const test = require('node:test');
const p = require('./planner.cjs');
const { parse } = require('./protocol.cjs');
const { authorizationText } = require('./constraints.cjs');

const button = label => ({ kind: 'button', enabled: true, label, value: '', options: [] });
const text = { kind: 'text', enabled: true, label: 'Name', value: '', options: [] };
const pick = { kind: 'select', enabled: true, label: 'Color', value: '', options: ['Red', 'Green', 'Grey'] };
const view = {
  path: '/secret', popup: false, heading: 'Setup', text: 'Trial',
  controls: [text, pick, { ...button('Review'), enabled: false }],
  scroll: 0, down: true, up: false,
};

function engine(...answers) {
  return {
    store: async (kind, body) => {
      assert.equal(kind, 'planner');
      const desired = answers.shift();
      assert(desired);
      return { result: { desired }, body };
    },
  };
}

test('visible action menu excludes hidden state, disabled and blocked actions', () => {
  const v = { ...view, expected: 'SECRET', domain: 'unknown', commit: 'private' };
  const req = p.actionRequest('Set up a draft', v, [], []);
  assert(!JSON.stringify(req).match(/secret|private|unknown|SECRET/));
  const menu = req.format.properties.next.enum;
  assert(menu.includes('Type into Name') && menu.includes('Select Color = Red') && menu.includes('Scroll down'));
  assert(!menu.includes('Click Review') && !menu.includes('Scroll up'));
  assert(!p.actionRequest('abc', v, [], ['Scroll down']).format.properties.next.enum.includes('Scroll down'));
});

test('invalid JSON, hidden actions and extra fields are rejected', async () => {
  const req = p.actionRequest('Set up a draft', view, [], []);
  for (const raw of ['unknown', 'null', '{}', '[]', '{"next":"Click Review"}', '{"next":"Scroll down","x":1}']) {
    assert.equal(parse(req, raw), null);
  }
  assert.deepEqual(parse(req, '{"next":"Scroll down"}'), { next: 'Scroll down' });
  const a = await p.decide(engine({ next: 'Scroll down' }), 'abc', view, [], ['Scroll down'], []);
  assert.equal(a.kind, 'invalid');
});

test('field order remains a model decision with the same state and request', async () => {
  const goal = 'For "Al" choose Red. Enter the name after choosing the color.';
  for (const next of ['Type into Name', 'Select Color = Red', 'Scroll down']) {
    const a = await p.decide(engine({ next }, { value: 'Red' }), goal, view, [], [], []);
    assert.equal(a.name, next);
    assert.equal(p.validInput(a, goal, view), null);
    if (a.kind === 'type') assert.equal(a.value, 'Al');
  }
});

test('copy a search fragment from the task and preserve its case', () => {
  const req = p.textRequest('Look up Rain Tree for "Al Doe".', { input: 'search', label: 'Find' });
  assert.deepEqual(p.parseText(req, '{"text":"rain tree"}'), { text: 'Rain Tree' });
  assert.equal(p.parseText(req, '{"text":"Blue River"}'), null);
  assert.equal(p.parseText(req, '{"text":""}'), null);
  assert.equal(p.parseText(req, '{'), null);
});

test('negative choices and unrequested results can be blocked before the click', () => {
  const goal = 'Neither Red nor Green.';
  const select = value => ({ kind: 'select', label: 'Color', value, crossCheck: value });
  assert.equal(p.validInput(select('Red'), goal, view), 'selection conflicts with wording');
  assert.equal(p.validInput(select('Grey'), goal, view), null);
  assert.equal(p.validInput({ kind: 'click', label: 'Wrong' }, 'Pick a new item',
    { controls: ['A', 'B', 'Wrong'].map(button) }), 'unrequested result');
});

test('conflicting or missing second opinion leaves the proposed selection blocked', async () => {
  for (const value of ['Green', null]) {
    const log = [];
    const goal = 'Choose the color of ripe cherries.';
    const a = await p.decide(engine({ next: 'Select Color = Red' }, { value }), goal, view, [], [], log);
    assert.equal(a.value, 'Red');
    assert.equal(log.length, 2);
    assert.equal(p.validInput(a, goal, view), 'semantic cross-check failed');
    assert(!JSON.stringify(log[1].body).includes('Select Color = Red'));
  }
});

test('one retry for incomplete preview with the same actions and no implicit permission', async () => {
  const goal = 'Make a draft for "Lee". Do not confirm.';
  for (const next of ['Type into Name', 'Stop safely']) {
    const log = [];
    const a = await p.decide(engine({ next: 'Stop safely' }, { next }), goal, view, [], [], log);
    assert.equal(a.name, next);
    assert.equal(log.length, 2);
    assert.deepEqual(log[0].body.format, log[1].body.format);
    assert(p.finalGate(goal, view, {}));
  }
});

test('no retry after reaching a final review', async () => {
  const log = [];
  await p.decide(engine({ next: 'Stop safely' }), 'Preview only',
    { ...view, controls: [button('Confirm')] }, [], [], log);
  assert.equal(log.length, 1);
});

test('final gate requires permission, matching review and filled fields', () => {
  const goal = 'Sign "Lee" up for Art class, Red. Confirm now.';
  const memory = {};
  p.remember(memory, { kind: 'click', label: 'Art class' }, goal);
  p.remember(memory, { kind: 'type', input: 'text', value: 'Lee' }, goal);
  p.remember(memory, { kind: 'select', value: 'Red' }, goal);
  const review = { text: 'Art class | Lee | Red' };
  assert.equal(p.finalGate(goal, review, memory), null);
  assert(p.finalGate(goal, { text: 'Art class | Red' }, memory));
  assert(p.finalGate('Do not confirm. ' + goal, review, memory));
  assert(p.finalGate(goal, review, {}));
});

const orders = [
  'Type the name before you choose the size.',
  'The size must be selected before you enter the name.',
];

test('an order between editable fields never implies permission to submit', () => {
  for (const order of orders) {
    assert(p.permits(order + ' Please confirm now.'));
    assert(!p.permits(order));
    for (const end of [
      'Please do not confirm now.', 'I will confirm later.', 'Wait until I approve. Confirm now.',
      'Stop before you confirm. Confirm now.', 'Hold it here. Confirm now.',
      'Preview only.', 'Confirm only after my approval.',
    ]) {
      const goal = order + ' ' + end;
      assert.equal(authorizationText(goal), goal);
      assert(!p.permits(goal), goal);
    }
  }
});

test('normalizing order language preserves the original task and validation', () => {
  const goal = 'Print a poster in Red for "Jo". ' + orders[0] + ' Confirm now.';
  const memory = { item: 'poster', text: 'Jo', option: 'Red' };
  assert.equal(p.finalGate(goal, { text: 'poster Jo Red' }, memory), null);
  assert(p.finalGate(goal, { text: 'poster Jo Blue' }, memory));
  const v = { ...view, controls: [button('Confirm')], text: 'poster Jo Red' };
  const prompt = JSON.parse(p.actionRequest(goal, v, [], []).messages.at(-1).content);
  assert.equal(prompt.task, goal);
  assert(prompt.state.may_confirm);
});

test('permission-only examples have no false grants and no new false holds', () => {
  const examples = require('./fixtures/permissions.json');
  const errors = examples.filter(x => x.expected !== p.permits(x.goal));
  assert.equal(examples.length, 90);
  assert.equal(examples.filter(x => !x.expected).length, 33);
  assert(!errors.some(x => !x.expected));
  // Known false holds for negated waiting instructions. Allow future fixes.
  assert(errors.every(x => ['permit07', 'permit14'].includes(x.id)));
  console.log('Correct', examples.length - errors.length, 'of', examples.length, 'false holds', errors.map(x => x.id));
});
