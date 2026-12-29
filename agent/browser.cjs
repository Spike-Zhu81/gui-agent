'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {pointToCSS,sha}=require('./engines.cjs');
const domains=['library','lab','events'];
const load=site=>{assert(domains.includes(site));return fs.readFileSync(path.join(__dirname,'pages',site+'.html'))};
const launch=()=>chromium.launch({...(process.env.GUI_AGENT_BROWSER==='chromium'?{}:{channel:'msedge'}),headless:true,args:['--disable-background-networking','--disable-sync','--no-first-run']});
const ms=t=>Math.round(performance.now()-t);
async function open(browser,site,width){
  const body=load(site),prefix='http://suite.localhost/'+site+'/';
  const ctx=await browser.newContext({viewport:{width,height:824},offline:true,locale:'en-US',reducedMotion:'reduce',serviceWorkers:'block',deviceScaleFactor:1,acceptDownloads:false});
  await ctx.route('**/*',async r=>{
    if(r.request().url().startsWith(prefix)&&r.request().isNavigationRequest()&&r.request().method()==='GET')
      return r.fulfill({status:200,body,contentType:'text/html; charset=utf-8'});
    return r.abort();
  });
  const errors=[],page=await ctx.newPage();page.setDefaultTimeout(4000);
  page.on('pageerror',err=>errors.push(err.message));
  await page.addInitScript(()=>{
    const label=b=>b?.tagName==='BUTTON'?b.innerText.trim():b?.getAttribute('aria-label');
    for(const name of ['click','input','change'])document.addEventListener(name,e=>{
      if(!e.isTrusted)return;
      const b=e.target.closest('button,input,select');
      if(!b)return;
      const list=JSON.parse(sessionStorage.getItem('events6')||'[]');
      list.push({event:name,label:label(b),value:b.value||'',page:location.pathname});
      sessionStorage.setItem('events6',JSON.stringify(list));
    },true);
  });
  await page.goto(prefix+'home',{waitUntil:'load'});
  return {page,ctx,errors};
}
async function state(page){
  await page.waitForLoadState('domcontentloaded');
  const v=await page.evaluate(()=>{
    const modal=document.querySelector('dialog[open]'),root=modal||document.body;
    const visible=(e,entire=false)=>{
      if(!e||!e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}))return false;
      const b=e.getBoundingClientRect();
      return b.width>0&&b.height>0&&(entire?b.top>=0&&b.bottom<=innerHeight&&b.left>=0&&b.right<=innerWidth:b.top<innerHeight&&b.bottom>0&&b.left<innerWidth&&b.right>0);
    };
    const controls=[];
    for(const e of root.querySelectorAll('input,button,select')){
      if(!visible(e,true))continue;
      const b=e.getBoundingClientRect(),hit=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
      if(!hit||!e.contains(hit))continue;
      const kind=e.tagName==='BUTTON'?'button':e.tagName==='SELECT'?'select':e.type==='search'?'search':'text';
      const label=kind==='button'?e.innerText.trim():e.getAttribute('aria-label');
      controls.push({kind,label,enabled:!e.disabled,value:kind==='button'?'':e.value,
        options:kind==='select'?[...e.options].filter(o=>o.value&&!o.disabled).map(o=>o.text.trim()):[]});
    }
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    const items=[];
    for(let n=walker.nextNode();n;n=walker.nextNode()){
      const p=n.parentElement,s=n.textContent.trim();
      if(!s||p.closest('script,style,svg,select,input,button,template,noscript')||!visible(p))continue;
      const range=new Range();range.selectNodeContents(n);
      const r=range.getBoundingClientRect();if(!r.width||!r.height||r.bottom<=0||r.top>=innerHeight)continue;
      items.push(s.replace(/\s+/g,' '));
    }
    return {path:location.pathname,popup:!!modal,heading:items[0]||'',text:items.join(' | ').slice(0,1050),controls,
      scroll:Math.round(scrollY),up:!modal&&scrollY>1,down:!modal&&scrollY+innerHeight<document.documentElement.scrollHeight-1};
  });
  assert(v.controls.every(c=>c.label));assert.equal(new Set(v.controls.map(c=>c.label)).size,v.controls.length);
  return v;
}
async function shot(page,root){
  await page.mouse.move(1,1);
  const image=await page.screenshot({type:'png',animations:'disabled',scale:'css'});
  const screen='screens/'+sha(image)+'.png',f=path.join(root,screen);
  if(!fs.existsSync(f))fs.writeFileSync(f,image,{flag:'wx'});
  return {image,screen};
}
async function at(page,css){
  if(!css)return null;
  return page.evaluate(([x,y])=>{
    const e=document.elementFromPoint(x,y)?.closest('button,input,select');
    if(!e||e.disabled)return null;
    return e.tagName==='BUTTON'?e.innerText.trim():e.getAttribute('aria-label');
  },css);
}
const selector=(page,c)=>c.kind==='button'?page.getByRole('button',{name:c.label,exact:true}):page.getByLabel(c.label,{exact:true});
const events=page=>page.evaluate(()=>JSON.parse(sessionStorage.getItem('events6')||'[]'));
function description(c){
  return c.kind==='button'?'The '+c.label+' button.':'The '+(c.kind==='select'?'dropdown menu':'text input field')+' labeled '+c.label+'.';
}
async function act(page,engine,v,a,s,image,width,vision){
  const from=(await events(page)).length;
  const start=performance.now();
  if(a.kind==='scroll'){
    await page.mouse.move(width/2,390);await page.mouse.wheel(0,a.value*635);
    await page.waitForFunction(y=>Math.abs(scrollY-y)>2,v.scroll,{timeout:1800});
    await page.waitForTimeout(110);s.method='wheel';
  }else{
    const c=v.controls.find(x=>x.label===a.label&&x.enabled);assert(c);
    const loc=selector(page,c);s.method=vision?'fallback':'direct';
    const info=description(c);s.instruction=info;
    if(vision){
      for(const prefix of ['first','second']){
        const anchor=prefix==='first'?null:s.locations[0].result.point;
        if(prefix==='second'&&!anchor)break;
        const q=await engine.locate(image,info,anchor);s.locations.push(q);
        const xy=pointToCSS(q.result.point,width,824),hit=await at(page,xy);
        s[prefix+'_css']=xy;s[prefix+'_label']=hit;
        if(hit===a.label){s.method=prefix==='first'?'first':'zoom';s.css=xy;break}
      }
    }
    // A native select is a browser-owned popup. Focus the chosen control at the verified point,
    // dismiss its native picker, then use native Home/ArrowDown/Enter keys to make the selection.
    const go=async()=>{
      if(s.css)await page.mouse.click(...s.css);else await loc.click();
    };
    if(a.kind==='click'){
      const old=page.url();
      await go();
      await page.waitForTimeout(75);
      if(page.url()!==old)await page.waitForLoadState('load');
    }else{
      await go();
      if(a.kind==='select')await page.keyboard.press('Escape');
      assert(await loc.evaluate(e=>document.activeElement===e),'focus mismatch: '+c.label);
      if(a.kind==='type'){
        await page.keyboard.press('Control+a');await page.keyboard.insertText(a.value);
      }else{
        const n=c.options.indexOf(a.value);assert(n>=0);
        await page.keyboard.press('Home');
        for(let i=0;i<n;i++)await page.keyboard.press('ArrowDown');
        await page.keyboard.press('Enter');await page.keyboard.press('Escape');
      }
      assert.equal(await loc.inputValue(),a.value);
    }
  }
  s.observed=(await events(page)).slice(from);
  if(a.kind!=='scroll'){
    const kind=a.kind==='click'?'click':a.kind==='type'?'input':'change';
    const evt=s.observed.filter(e=>e.event===kind).at(-1);
    assert.equal(evt?.label,a.label,'trusted event mismatch');
    if(kind!=='click')assert.equal(evt.value,a.value);
  }
  s.action_ms=ms(start);
}
module.exports={domains,load,launch,open,state,shot,events,act,description,ms};
