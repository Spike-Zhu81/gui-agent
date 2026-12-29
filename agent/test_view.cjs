'use strict';
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {pathToFileURL,fileURLToPath}=require('node:url');
const {launch}=require('./browser.cjs');
async function run(dir){
  const browser=await launch(),file=pathToFileURL(path.resolve(dir,'replay.html')).href;
  const rows=JSON.parse(fs.readFileSync(path.join(dir,'details.json'),'utf8'));
  const checkOrder=JSON.parse(fs.readFileSync(path.join(dir,'audit.json'),'utf8')).orders;
  for(const r of rows)if(checkOrder.find(x=>x.id===r.id).order_ok===false)r.success=false;
  const first=rows[0],last=rows.at(-1);
  try{
    for(const width of [1440,390]){
      const issues=[],page=await browser.newPage({viewport:{width,height:940},offline:true});
      page.on('pageerror',e=>issues.push(String(e)));
      page.setDefaultTimeout(3500);
      async function check(){
        const state=await page.evaluate(async()=>{
          const img=document.querySelector('#frame img');
          if(img)await img.decode();
          return {links:[...document.querySelectorAll('a')].map(a=>a.href),
            width:document.documentElement.scrollWidth,id:document.querySelector('#case').value,
            loaded:img?.naturalWidth||0,label:document.querySelector('#stepLabel').textContent};
        });
        assert(state.width<=width+1,'Horizontal overflow at '+width+' px, got '+state.width);
        if(state.id)assert(state.loaded>0);
        for(const f of state.links)assert(fs.existsSync(fileURLToPath(f)),f);
        return state;
      }
      await page.goto(file+'#'+last.id);
      assert.equal((await check()).id,last.id);
      assert.equal(await page.locator('#case option').count(),rows.length);
      if(rows.length>1){
        await page.click('#prev');assert.equal((await check()).id,rows.at(-2).id);
        await page.click('#next');assert.equal((await check()).id,last.id);
      }
      await page.selectOption('#case',first.id);assert.equal((await check()).id,first.id);
      await page.click('#forward');await check();
      await page.click('#back');await check();
      await page.click('#final');assert.equal((await check()).label,'最终画面');
      for(const domain of new Set(rows.map(r=>r.domain))){
        await page.selectOption('#domain',domain);
        assert.equal(await page.locator('#case option').count(),rows.filter(r=>r.domain===domain).length);
        await check();
      }
      await page.selectOption('#domain','');
      for(const outcome of ['fail','pass']){
        await page.selectOption('#outcome',outcome);
        const filtered=rows.filter(r=>r.success===(outcome==='pass'));
        assert.equal(await page.locator('#case option').count(),filtered.length);
        assert.equal(await page.locator('#body').isVisible(),!!filtered.length);
        await check();
      }
      await page.selectOption('#outcome','');
      for(const flag of ['preview','commit']){
        await page.selectOption('#intent',flag);
        assert.equal(await page.locator('#case option').count(),rows.filter(r=>r.commit===(flag==='commit')).length);
        await check();
      }
      assert.deepEqual(issues,[]);
      console.log(width,rows.length,'PASS');await page.close();
    }
  }finally{await browser.close()}
}
run(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1});
