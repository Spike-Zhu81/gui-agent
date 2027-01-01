'use strict';

// Optional planner-only demo. The historical experiment also ran a visual grounder.
const { spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const { join, resolve } = require('node:path');
const { parseArgs } = require('node:util');
const { tasks } = require('./tasks.cjs');
const web = require('./web.cjs');

function planner({ python, base, adapter }) {
  const args = ['-B', '-u', '-X', 'utf8', join(__dirname, 'planner.py'), '--base', resolve(base)];
  if (adapter) args.push('--adapter', resolve(adapter));
  const child = spawn(python, args, {
    shell: false, windowsHide: true, stdio: ['pipe', 'pipe', 'inherit'],
    env: { ...process.env, HF_HUB_OFFLINE: '1', TRANSFORMERS_OFFLINE: '1' }
  });
  const lines = createInterface({ input: child.stdout, crlfDelay: Infinity });
  const input = lines[Symbol.asyncIterator]();
  let failure;
  const fail = err => { failure = err; lines.close(); };
  child.once('error', fail);
  child.stdin.once('error', fail);
  async function read() {
    const timer = setTimeout(() => fail(new Error('Planner timed out')), 300_000);
    try {
      const { value, done } = await input.next();
      if (failure) throw failure;
      if (done) throw new Error('Planner closed before replying');
      const reply = JSON.parse(value);
      if (reply.error) throw new Error('Planner rejected the request');
      return reply;
    } finally {
      clearTimeout(timer);
    }
  }
  const lora = Boolean(adapter);
  return {
    async ready() {
      const hello = await read();
      if (hello.ready !== true || hello.adapter !== lora) throw new Error('Unexpected planner setup');
    },
    async choose(data) {
      child.stdin.write(JSON.stringify({ lora, role: 'nav', data }) + '\n');
      const { index, p, enabled } = await read();
      if (enabled !== lora || !Array.isArray(p) || p.length !== data.controls.length ||
          !p.every(Number.isFinite) || p[index] !== Math.max(...p)) {
        throw new Error('Inconsistent planner response');
      }
      return index;
    },
    close() {
      lines.close();
      if (!child.stdin.destroyed) child.stdin.end('{"quit":true}\n');
      const timer = setTimeout(() => child.kill(), 5000);
      timer.unref();
      child.once('close', () => clearTimeout(timer));
    }
  };
}

async function episode(page, task, choose, report = console.log) {
  const history = [];
  let state = task.init();
  let view = await web.show(page, task, state);
  while (view.controls.length && history.length < 30) {
    const index = await choose(web.input(task.goal, view, history));
    if (!Number.isInteger(index) || !view.controls[index]) throw new Error('Invalid action index');
    const { label, rect: [x, y, w, h] } = view.controls[index];
    await page.mouse.click(x + w / 2, y + h / 2);
    const actual = await page.evaluate(() => window.clicked);
    if (actual !== index) throw new Error('Browser click did not match the selected button');
    history.push({ page: view.page, text: view.text, label });
    report(history.length, view.page, '->', label);
    state = task.move(state, actual);
    view = await web.show(page, task, state);
  }
  return { task: task.id, steps: history.length, ...task.grade(state) };
}

async function main() {
  const { values } = parseArgs({ options: {
    task: { type: 'string' }, base: { type: 'string' }, adapter: { type: 'string' },
    python: { type: 'string', default: 'python' }, channel: { type: 'string' }
  } });
  const task = tasks.find(t => t.id === values.task?.toLowerCase());
  if (!task || !values.base || ![undefined, 'msedge', 'chrome'].includes(values.channel)) {
    throw new Error('Usage: node run.cjs --task c03 --base DIR [--adapter DIR] [--python python] [--channel msedge|chrome]');
  }
  const { chromium } = require('playwright');
  const service = planner(values);
  try {
    await service.ready();
    const browser = await chromium.launch({ headless: true, channel: values.channel });
    try {
      const { page } = await web.open(browser);
      console.log('Planner only, button centers, LoRA', Boolean(values.adapter));
      console.log(await episode(page, task, service.choose));
    } finally {
      await browser.close();
    }
  } finally {
    service.close();
  }
}

module.exports = { episode };
if (require.main === module) main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
