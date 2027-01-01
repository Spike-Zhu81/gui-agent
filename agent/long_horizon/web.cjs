'use strict';
const fs = require('node:fs');
const assert = require('node:assert/strict');
const html = fs.readFileSync(__dirname + '/sites/page.html', 'utf8');
const viewport = { width: 1280, height: 900 };

async function open(browser) {
  const ctx = await browser.newContext({
    viewport, deviceScaleFactor: 1, locale: 'en-US', offline: true,
    acceptDownloads: false, serviceWorkers: 'block', reducedMotion: 'reduce'
  });
  try {
    await ctx.route('**/*', route => route.abort());
    const page = await ctx.newPage();
    page.setDefaultTimeout(6000);
    await page.setContent(html);
    return { page, ctx };
  } catch (error) {
    await ctx.close();
    throw error;
  }
}

// Pass only the screen to the browser. The evaluator keeps state and grading keys.
async function show(page, t, s) {
  const v = t.view(s);
  const result = await page.evaluate(([theme, title, view]) => {
    window.render(theme, title, view);
    const get = id => document.getElementById(id).innerText;
    const controls = window.__widgets8.map(button => {
      const box = button.getBoundingClientRect();
      const label = button.innerText;
      const rect = [box.x, box.y, box.width, box.height];
      const center = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
      if (!button.contains(center) || box.bottom > innerHeight || box.right > innerWidth) {
        throw Error('button bounds ' + label);
      }
      return { kind: 'button', title: label, label, rect };
    });
    if (document.body.scrollHeight > innerHeight || document.body.scrollWidth > innerWidth) {
      throw Error('page bounds ' + title);
    }
    return { title: get('service'), page: get('page'), text: get('text'), controls };
  }, [t.id[0], t.title, v]);
  assert.deepEqual(result.controls.map(c => c.label), v.actions);
  assert.equal(result.title, t.title);
  assert.equal(result.text.trim(), v.text.trim());
  return result;
}

// Preserve the benchmark prompt exactly. Include the last five actions and one
// observation per distinct screen, up to three, newest first.
function input(goal, v, h) {
  const seen = [];
  for (const x of h.slice().reverse()) {
    if (!seen.some(d => d.page === x.page)) seen.push(x);
    if (seen.length >= 3) break;
  }
  const previous = seen.map(x =>
    x.page + ' | ' + x.text.slice(0, 235) + ' | clicked ' + x.label
  ).join('\n');
  return {
    goal,
    text: 'Visible: ' + v.title + ' / ' + v.page + '\n' + v.text +
      '\nPrevious pages (newest first):\n' + previous,
    history: h.slice(-5).map(x => x.label),
    controls: v.controls.map(c => ({ kind: 'button', label: c.label, value: '' }))
  };
}

module.exports = { open, show, input, viewport };
