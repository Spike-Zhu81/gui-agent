'use strict';
// Recalculate the study from zero-based action indices, without a browser or weights.
const assert = require('node:assert/strict');
const { tasks, order, validate } = require('./tasks.cjs');
const labels = require('./probes.cjs');
const episodes = require('./results/episodes.json');
const probes = require('./results/probes.json');

const models = ['base', 'v5'];
const total = xs => xs.reduce((a, b) => a + b, 0);
const mean = xs => total(xs) / xs.length;
const pct = x => (x * 100).toFixed(1) + '%';
const isMs = n => Number.isFinite(n) && n > 0;

function play(t, record) {
  const { actions, method, wallMs, gpuWh } = record;
  assert(isMs(wallMs) && Number.isFinite(gpuWh) && gpuWh > 0);
  assert(Array.isArray(actions) && actions.length > 0 && actions.length <= 30);
  assert(/^[FZD]+$/.test(method) && method.length === actions.length);
  let state = t.init();
  const seen = new Set();
  const steps = actions.map((index, i) => {
    const v = t.view(state);
    assert(!t.grade(state).done, t.id + ' action after termination');
    assert(Number.isInteger(index) && index >= 0 && index < v.actions.length, t.id);
    const key = JSON.stringify([v.page, v.text, v.actions, index]);
    const repeated = seen.has(key);
    seen.add(key);
    state = t.move(state, index);
    const { progress } = t.grade(state);
    return { page: v.page, label: v.actions[index], repeated, progress, method: method[i] };
  });
  const grade = t.grade(state);
  assert.equal(grade.done, t.view(state).actions.length === 0);
  assert(grade.done || steps.length === 30, t.id + ' incomplete trial');
  return { ...record, grade, steps, repeats: steps.filter(s => s.repeated).length };
}

function replay() {
  const refs = validate();
  assert.equal(total(refs.map(t => t.min)), 686);
  assert.equal(episodes.length, tasks.length * models.length);
  let cursor = 0;
  return tasks.map((t, pos) => {
    const pair = { t };
    for (const model of order(pos)) {
      const record = episodes[cursor++];
      assert.equal(record.id, t.id);
      assert.equal(record.model, model);
      pair[model] = play(t, record);
    }
    return pair;
  });
}

function matched() {
  const keys = labels();
  assert.equal(probes.length, keys.length);
  return keys.map(({ id, step, options, valid }, i) => {
    const p = probes[i];
    assert.equal(p.id, id);
    assert.equal(p.step, step);
    const result = { id, step };
    for (const model of models) {
      const j = p[model], ms = p[model + 'Ms'];
      assert(Number.isInteger(j) && j >= 0 && j < options.length && isMs(ms));
      const hit = valid.includes(j);
      // For the one overwritten field, also score a stricter initial value.
      const strict = id === 'c04' && step === 8 ? options[j] === '15 seats' : hit;
      result[model] = { hit, strict, ms };
    }
    return result;
  });
}

function summary(pairs, pairedSteps, model) {
  const trials = pairs.map(x => x[model]);
  const states = pairedSteps.map(x => x[model]);
  const clicks = trials.flatMap(r => r.steps);
  return {
    passed: trials.filter(r => r.grade.ok).length,
    wrongSubmit: trials.filter(r => r.grade.done && !r.grade.ok).length,
    progress: pct(mean(trials.map(r => r.grade.progress))),
    repeats: total(trials.map(r => r.repeats)),
    clicks: clicks.length,
    hits: states.filter(s => s.hit).length,
    strictHits: states.filter(s => s.strict).length,
    plannerMs: mean(states.map(s => s.ms)).toFixed(2),
    taskSeconds: (mean(trials.map(r => r.wallMs)) / 1000).toFixed(2),
    gpuWh: total(trials.map(r => r.gpuWh)).toFixed(2)
  };
}

function verify() {
  const pairs = replay(), pairedSteps = matched();
  const results = models.map(m => summary(pairs, pairedSteps, m));
  assert.deepEqual(results, [
    { passed: 0, wrongSubmit: 3, progress: '7.1%', repeats: 652, clicks: 819, hits: 81,
      strictHits: 81, plannerMs: '145.38', taskSeconds: '26.29', gpuWh: '40.56' },
    { passed: 0, wrongSubmit: 2, progress: '15.9%', repeats: 584, clicks: 867, hits: 100,
      strictHits: 99, plannerMs: '145.41', taskSeconds: '30.45', gpuWh: '46.09' }
  ]);
  const how = code => episodes.map(r => r.method).join('').split(code).length - 1;
  assert.deepEqual(['F', 'Z', 'D'].map(how), [1448, 54, 184]);
  const signs = pairs.map(p => Math.sign(p.v5.grade.progress - p.base.grade.progress));
  assert.deepEqual([1, -1, 0].map(sign => signs.filter(s => s === sign).length), [14, 2, 14]);
  return { pairs, pairedSteps, results };
}

function main() {
  const { pairs, pairedSteps, results } = verify();
  console.table(results.map((row, i) => ({ model: models[i], ...row })));
  for (const group of ['a', 'b', 'c']) {
    const subset = pairs.filter(p => p.t.id.startsWith(group));
    const steps = pairedSteps.filter(x => x.id.startsWith(group));
    console.log(group.toUpperCase(), ...models.map(m => {
      const { progress, hits } = summary(subset, steps, m);
      return m + ' progress=' + progress + ' probes=' + hits + '/' + steps.length;
    }));
  }
  const args = process.argv.slice(2);
  if (!args.length) return;
  const pair = pairs.find(p => p.t.id === args[1]?.toLowerCase());
  if (args.length !== 2 || args[0] !== '--show' || !pair) {
    console.error('Usage: node verify.cjs [--show c03]');
    process.exitCode = 2;
    return;
  }
  console.log(pair.t.id, pair.t.zh, pair.t.goal);
  const format = s => s ? s.page + ' / ' + s.label + ' (' + pct(s.progress) + ')' + (s.repeated ? ' *' : '') : '';
  console.log('* = same observation and action seen earlier in this run');
  console.table(Array.from({ length: Math.max(pair.base.steps.length, pair.v5.steps.length) }, (_, i) =>
    ({ step: i + 1, base: format(pair.base.steps[i]), v5: format(pair.v5.steps[i]) })));
}

module.exports = { verify, play };
if (require.main === module) main();
