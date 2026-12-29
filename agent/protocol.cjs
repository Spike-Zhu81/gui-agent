'use strict';

const { planner } = require('./config.json');

// Ollama constrains each field to one of the candidates in the current view.
function request(goal, menus, system, show = true) {
  const properties = Object.fromEntries(
    Object.entries(menus).map(([key, labels]) => [key, { type: 'string', enum: labels }])
  );
  return {
    model: planner, stream: false, think: false, keep_alive: '4m',
    format: { type: 'object', properties, required: Object.keys(properties), additionalProperties: false },
    options: { temperature: 0, num_ctx: 4096, num_predict: 112, seed: 109 },
    messages: [
      { role: 'system', content: system },
      { role: 'user', content: show ? JSON.stringify({ options: menus, request: goal }) : goal },
    ],
  };
}

function parse(body, raw) {
  const properties = body.format.properties;
  let value;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!value || Array.isArray(value) || typeof value !== 'object') return null;
  const keys = Object.keys(properties);
  if (Object.keys(value).length !== keys.length) return null;
  return keys.every(key => properties[key].enum.includes(value[key])) ? value : null;
}

async function infer(engine, body, decoder = parse) {
  // The same interface can consume a recorded response during an offline audit.
  return engine.store('planner', body, async () => {
    const response = await fetch('http://127.0.0.1:11434/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(90000),
    });
    if (!response.ok) throw Error('Planner HTTP ' + response.status);
    const x = await response.json();
    const raw = x.message?.content || '';
    return {
      desired: decoder(body, raw), raw,
      eval_count: x.eval_count, prompt_eval_count: x.prompt_eval_count,
      total_duration_ns: x.total_duration, load_duration_ns: x.load_duration,
    };
  });
}

async function query(engine, prompt, log) {
  const response = await infer(engine, prompt);
  log.push(response);
  return response.result.desired;
}

module.exports = { request, parse, infer, query };
