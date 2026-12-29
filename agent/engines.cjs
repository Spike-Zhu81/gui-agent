'use strict';
// Loopback Ollama for planning. The CUDA locator speaks JSON over stdin/stdout.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {spawn} = require('node:child_process');
const readline = require('node:readline');
const assert = require('node:assert/strict');
const cfg = require('./config.json');

const sha = b => crypto.createHash('sha256').update(b).digest('hex');
const api = 'http://127.0.0.1:11434';

async function ollama(route, body = null) {
  const opts = {signal: AbortSignal.timeout(route === '/api/chat' ? 240000 : 15000)};
  if (body) Object.assign(opts, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  const res = await fetch(api + route, opts);
  if (!res.ok) throw Error('Ollama ' + res.status + ' ' + (await res.text()).slice(0, 300));
  return res.json();
}

function pointToCSS(pt, width, height) {
  if (!Array.isArray(pt) || pt.length !== 2 || !pt.every(x => Number.isFinite(x) && x >= 0 && x <= 1000)) {
    return null;
  }
  return [Math.min(width - 1, Math.floor(pt[0] * width / 1000)),
          Math.min(height - 1, Math.floor(pt[1] * height / 1000))];
}

function workerCommand(env = process.env, platform = process.platform) {
  const distro = platform === 'win32' && env.GUI_AGENT_WSL_DISTRO;
  const python = env.GUI_AGENT_PYTHON || (platform === 'win32' && !distro ? 'python' : 'python3');
  const args = ['-B', '-X', 'utf8', 'grounder.py'];
  if (!distro) return [python, ...args];
  // Paths forwarded to WSL are Linux paths. Preserve whitespace by passing argv directly.
  const vars = ['GUI_AGENT_ADAPTER', 'GUI_AGENT_EXPERIMENT']
    .filter(k => env[k]).map(k => k + '=' + env[k]);
  return ['wsl.exe', '-d', distro, '--exec', 'env', ...vars, python, ...args];
}

class Engines {
  constructor(out, cache = false) {
    this.out = out;
    this.cache = cache;
    this.responses = new Map();
    this.evidence = path.join(out, 'inferences');
    fs.mkdirSync(this.evidence);
    this.stats = {};
    this.index = 0;
  }

  async open(plan, vision) {
    if (plan) {
      const chosen = (await ollama('/api/tags')).models.find(x => x.name === cfg.planner);
      assert(chosen?.digest, 'Missing local Ollama model: ' + cfg.planner);
      this.stats.ollama = {
        ...(await ollama('/api/version')), name: chosen.name, digest: chosen.digest,
        reference_match: chosen.digest === cfg.ollama_digest
      };
      this.stats.originallyLoaded = (await ollama('/api/ps')).models.some(m => m.name === cfg.planner);
      const warm = performance.now();
      const probe = await ollama('/api/chat', {
        model: cfg.planner, stream: false, think: false, keep_alive: '4m',
        options: {temperature: 0, num_ctx: 4096, num_predict: 8, seed: 109},
        messages: [{role: 'user', content: 'Reply with OK.'}]
      });
      this.stats.ollama.warmup = {
        ms: Math.round(performance.now() - warm),
        prompt_eval_count: probe.prompt_eval_count, eval_count: probe.eval_count
      };
    }
    if (vision) {
      const [program, ...args] = workerCommand();
      const err = fs.openSync(path.join(this.out, 'grounder.log'), 'wx');
      try {
        this.worker = spawn(program, args, {
          cwd: __dirname, windowsHide: true, stdio: ['pipe', 'pipe', err]
        });
      } finally {
        fs.closeSync(err);
      }
      this.worker.on('error', e => { this.workerError = e; });
      this.worker.stdin.on('error', e => { this.workerError = e; });
      this.stream = readline.createInterface({input: this.worker.stdout, crlfDelay: Infinity})[Symbol.asyncIterator]();
      this.stats.grounder = await this.read(150000);
      assert(this.stats.grounder.ready && /^[a-f0-9]{64}$/.test(this.stats.grounder.adapter),
        'Invalid grounder handshake');
      this.stats.grounder.reference_match = this.stats.grounder.adapter === cfg.adapter;
    }
    return this.stats;
  }

  async read(ms) {
    let timeout;
    try {
      const next = await Promise.race([this.stream.next(), new Promise((_, reject) => {
        timeout = setTimeout(() => reject(Error('Visual worker timeout. Check grounder.log')), ms);
      })]);
      if (next.done) throw this.workerError || Error('Visual worker stopped. Check grounder.log');
      return JSON.parse(next.value);
    } finally {
      clearTimeout(timeout);
    }
  }

  async store(kind, request, call) {
    const key = sha(JSON.stringify([kind, request]));
    if (this.cache && this.responses.has(key)) return {...this.responses.get(key), cached: true};
    const start = performance.now();
    const result = await call();
    const file = 'model-' + String(++this.index).padStart(5, '0') + '.json';
    const row = {kind, key, file, cached: false, elapsed_ms: Math.round(performance.now() - start), result};
    fs.writeFileSync(path.join(this.evidence, file), JSON.stringify({...row, request}, null, 2), {flag: 'wx'});
    if (this.cache) this.responses.set(key, row);
    return row;
  }

  async locate(image, instruction, first = null) {
    const req = {sha256: sha(image), instruction, first, adapter: this.stats.grounder.adapter};
    return this.store('locator', req, async () => {
      if (this.workerError) throw this.workerError;
      this.worker.stdin.write(JSON.stringify({image: image.toString('base64'), instruction, first}) + '\n');
      const result = await this.read(60000);
      assert('point' in result);
      return result;
    });
  }

  async close() {
    if (this.worker?.pid && this.worker.exitCode === null && this.worker.signalCode === null) {
      await new Promise(resolve => {
        const timer = setTimeout(() => { this.worker.kill(); resolve(); }, 15000);
        this.worker.once('exit', () => { clearTimeout(timer); resolve(); });
        this.worker.stdin.end('{"quit":true}\n');
      });
    }
    if (this.stats.ollama && this.stats.originallyLoaded === false) {
      try {
        if ((await ollama('/api/ps')).models.some(m => m.name === cfg.planner)) {
          await ollama('/api/generate', {model: cfg.planner, keep_alive: 0, stream: false});
        }
      } catch (e) {
        console.warn('Ollama unload:', e.message);
      }
    }
  }
}

module.exports = {Engines, sha, pointToCSS, workerCommand};
