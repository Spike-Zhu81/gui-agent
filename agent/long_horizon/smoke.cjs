'use strict';
// Optional browser check, with no model or external website. Use
// node agent/long_horizon/smoke.cjs msedge to use a local installation of Edge.
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const { tasks, validate } = require('./tasks.cjs');
const web = require('./web.cjs');

async function smoke(channel) {
  const refs = validate();
  const browser = await chromium.launch({ channel, headless: true });
  let clicks = 0;
  try {
    const { page, ctx } = await web.open(browser);
    for (const [k, t] of tasks.entries()) {
      let state = t.init();
      for (const step of refs[k].ref) {
        const screen = await web.show(page, t, state);
        const control = screen.controls[step.index];
        assert.equal(control.label, step.label, t.id);
        const [x, y, width, height] = control.rect;
        await page.mouse.click(x + width / 2, y + height / 2);
        // The local page records only the first trusted click per render.
        const pick = await page.evaluate(() => window.clicked);
        assert.equal(pick, step.index, t.id);
        clicks++;
        state = t.move(state, pick);
      }
      await web.show(page, t, state);
      assert(t.grade(state).ok, t.id);
    }
    await ctx.close();
    assert.equal(clicks, 686);
    console.log('Reference replay passed:', tasks.length, 'workflows,', clicks, 'trusted clicks.');
  } finally {
    await browser.close();
  }
}

smoke(process.argv[2]).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
