'use strict';
// Generate a standalone report from the same checked public action indices as verify.cjs.
const fs = require('node:fs');
const { createHash } = require('node:crypto');
const { verify } = require('./verify.cjs');

function viewer() {
  const el = id => document.getElementById(id);
  const rows = JSON.parse(el('data').textContent);
  const menu = el('task'), range = el('step');
  const pct = n => (100 * n).toFixed(1) + '%';
  for (const row of rows) menu.add(new Option(row.name, row.id));

  function draw() {
    const row = rows[menu.selectedIndex], i = Number(range.value);
    el('position').textContent = i + ' / ' + range.max;
    el('prev').disabled = i === 1;
    el('next').disabled = i === Number(range.max);
    for (const model of ['base', 'v5']) {
      const { steps, status } = row[model];
      const step = steps[i - 1], progress = (step || steps.at(-1)).progress;
      const set = (part, text) => el(model + part).textContent = text;
      set('page', step ? step.page : '本轮已结束');
      set('action', step ? step.label : '无后续操作');
      set('repeat', step?.repeated ? '重复操作' : '');
      set('pct', pct(progress));
      el(model + 'bar').value = progress;
      set('result', '共 ' + steps.length + ' 步 · ' + status + ' · 最终进度 ' + pct(steps.at(-1).progress));
      Array.from(el(model + 'line').children).forEach((mark, j) => {
        mark.classList.toggle('active', j === i - 1);
      });
    }
  }

  function select(start) {
    const row = rows[menu.selectedIndex];
    el('goal').textContent = row.goal;
    range.max = Math.max(row.base.steps.length, row.v5.steps.length);
    range.value = start;
    for (const model of ['base', 'v5']) {
      const line = el(model + 'line');
      line.replaceChildren();
      for (let i = 0; i < range.max; i++) {
        const mark = document.createElement('span');
        const step = row[model].steps[i];
        mark.className = !step ? 'empty' : step.repeated ? 'repeat' : 'new';
        mark.textContent = step?.repeated ? '×' : '';
        line.append(mark);
      }
    }
    draw();
  }

  menu.onchange = () => select(1);
  range.oninput = draw;
  el('prev').onclick = () => { range.stepDown(); draw(); };
  el('next').onclick = () => { range.stepUp(); draw(); };
  menu.value = 'c03';
  select(14);
}

function card(id, name) {
  return `<article id="${id}">
    <h2>${name}</h2>
    <div id="${id}line" class="line" aria-hidden="true"></div>
    <small>操作前页面</small>
    <div id="${id}page" lang="en"></div>
    <small>所选动作 <strong id="${id}repeat"></strong></small>
    <div class="action" id="${id}action" lang="en"></div>
    <label for="${id}bar">操作后进度 <b id="${id}pct"></b></label>
    <progress id="${id}bar" max="1"></progress>
    <small id="${id}result"></small>
  </article>`;
}

function report() {
  const { pairs } = verify();
  const trial = ({ steps, grade }) => ({
    steps: steps.map(({ page, label, repeated, progress }) => ({ page, label, repeated, progress })),
    status: grade.ok ? '完成' : grade.done ? '错误提交' : '达到步数上限'
  });
  const data = pairs.map(({ t, base, v5 }) => ({
    id: t.id, name: t.id.toUpperCase() + '　' + t.zh, goal: t.goal,
    base: trial(base), v5: trial(v5)
  }));
  const code = '(' + viewer.toString().replace(/\r\n?/g, '\n') + ')();';
  const hash = createHash('sha256').update(code).digest('base64');
  return `<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-${hash}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GUI Agent · 双模型轨迹回放</title>
<style>
*{box-sizing:border-box}
body{margin:auto;max-width:1040px;padding:3vw;color:#17324a;background:#f3f6fa;font:16px/1.55 system-ui,sans-serif}
header{color:#146759;font-weight:750;letter-spacing:.13em;font-size:13px}
h1,h2{margin:.25em 0 .55em;line-height:1.3}h1{font-size:clamp(24px,4vw,32px)}h2{font-size:20px;color:var(--tone)}
small,p{color:#455970}small{display:block;font-size:14px}p{margin:.65em 0}
select,button{font:inherit;color:inherit;padding:6px 12px;background:white;border:1px solid #95aabd;border-radius:7px;cursor:pointer}
select{max-width:100%}button:disabled{opacity:.45;cursor:default}
nav,section,.line{display:flex;gap:12px}nav{align-items:center;flex-wrap:wrap;margin:20px 0}
input,progress{accent-color:var(--tone,#0a7465)}input{min-width:80px;flex:1}output{font-variant-numeric:tabular-nums}
article{flex:1;min-width:0;--tone:#24559e;background:white;border-top:4px solid var(--tone);border-radius:12px;padding:22px;box-shadow:0 4px 18px #2236530d}
#v5{--tone:#08705f}.line{margin:15px 0 20px;gap:2px}
.line span{flex:1;min-width:0;text-align:center;font:bold 12px/18px monospace;height:18px;border-radius:2px;background:var(--tone);color:white}
.line .repeat{background:#a04412}.line .empty{background:#e7ebf0}.line .active{outline:2px solid #121b29;outline-offset:2px}
.action{font-size:22px;font-weight:700;margin-bottom:14px}
small+div{margin-bottom:12px}strong{color:#a04412}b{float:right}progress{width:100%}
@media(max-width:730px){section{display:grid;grid-template-columns:100%}article{padding:16px}.line{gap:1px}.line span{font-size:9px}nav{gap:5px}button{padding:5px}}
</style>
<body>
<header>GUI AGENT　/　离线评测</header>
<h1>双模型轨迹回放</h1>
<label for="task">任务　</label><select id="task"></select>
<p id="goal" lang="en"></p>
<nav aria-label="回放控制">
<button id="prev">上一步</button><input id="step" type="range" min="1" aria-label="操作步数">
<output id="position" for="step"></output><button id="next">下一步</button>
</nav>
<section aria-live="polite">${card('base', '原版 4B')}${card('v5', '4B · LoRA 第五轮')}</section>
<p>每格代表一步，黑框标记当前步。× 表示此前在相同页面内容与选项下执行过同一动作。灰格表示该轮已结束，进度保留在最后一步。</p>
<small>两条轨迹按步数对齐，页面可能不同。进度由任务评分器计算，只有满足全部条件并正确提交才算完成。两版在 30 个合成任务中均完成 0 项。</small>
<script type="application/json" id="data">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>
<script>${code}</script>
</body></html>`;
}

const [file, ...extra] = process.argv.slice(2);
if (!file || extra.length || !/\.html$/i.test(file)) {
  console.error('Usage: node agent/long_horizon/replay.cjs OUTPUT.html');
  process.exitCode = 2;
} else {
  fs.writeFileSync(file, report(), { flag: 'wx' });
}
