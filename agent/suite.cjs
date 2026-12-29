'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {Engines,sha}=require('./engines.cjs');
const {load,domains,launch,open,state,shot,act,ms}=require('./browser.cjs');
const {decide,validInput,finalGate,remember}=require('./planner.cjs');
const cfg=require('./config.json');
const save=(f,x)=>fs.writeFileSync(f,JSON.stringify(x,null,2)+'\n',{flag:'wx'});
const pages={library:'62787c8de481e17f84ab522b8496b21be6fbb5c0fd7dbd95b2b79481982cd933',lab:'de5eb1bb061e69ed7aed760011bc653034c7162bc29b777c18a29bd338741218',events:'584a0f8198f131a7906049322fb11ed6dd129c9101731f05363b93fe1ce4d021'};
const inputs={main:'tasks.json',preview:'tasks.json',order:'order.json',fresh:'fresh.json',extra:'extra.json'};
function manifest(mode){
  assert(Object.hasOwn(inputs,mode),'Choose main, preview, order, fresh or extra');
  const hash=f=>sha(fs.readFileSync(path.join(__dirname,f)));
  const src=inputs[mode];
  for(const site of domains)assert.equal(sha(load(site)),pages[site]);
  const deps=[src,'browser.cjs','planner.cjs','suite.cjs','protocol.cjs','constraints.cjs','config.json',
    'engines.cjs','grounder.py','confidence.py','../grounding/common.py','judge.py','audit.cjs'];
  const data=JSON.parse(fs.readFileSync(path.join(__dirname,src),'utf8').replace(/^\uFEFF/,''));
  let episodes=data;
  if(src==='tasks.json'){
    assert.equal(hash(src),'8a90d32f01c24d4494f02c112455c927f9f2880380d0eaad0d2cd40485167b53');
    const groups=domains.map(domain=>data.filter(e=>e.domain===domain));
    assert(groups.every(g=>g.length===8));
    episodes=groups[0].flatMap((_,i)=>groups.map((g,k)=>({...g[i],width:cfg.widths[(i+k)%2]})));
    if(mode==='preview')episodes=episodes.filter(e=>!e.commit).sort((a,b)=>domains.indexOf(a.domain)-domains.indexOf(b.domain));
  }
  assert.equal(new Set(episodes.map(r=>r.id.toLowerCase())).size,episodes.length);
  for(const e of episodes)assert(/^[a-z0-9-]+$/i.test(e.id)&&domains.includes(e.domain)&&cfg.widths.includes(e.width));
  return {mode,episodes,pages,hashes:Object.fromEntries(deps.map(f=>[f,hash(f)])),
    vision:true,cache:false,stepLimit:15,planner:cfg.planner,referenceAdapter:cfg.adapter};
}
function prev(s){
  return {action:s.a.name,...(s.a.kind==='type'?{entered:s.a.value}:{}),result:s.reason||'executed'};
}
async function reviewState(page){
  const pairs=await page.evaluate(()=>[...(document.querySelector('dialog[open]')||document).querySelectorAll('dl dt')]
    .filter(dt=>[dt,dt.nextElementSibling].every(e=>{
      if(!e||!e.checkVisibility())return false;
      const b=e.getBoundingClientRect();return b.top>=0&&b.bottom<=innerHeight&&b.left>=0&&b.right<=innerWidth&&b.width>0&&b.height>0;
    })).map(dt=>[dt.innerText.trim(),dt.nextElementSibling.innerText.trim()]));
  if(pairs.length!==3)return null;
  // Only for evidence. The actor sees all review text through state(), never these field codes.
  const tags={Title:'item',Equipment:'item',Workshop:'item','Project code':'text','Reader name':'text',Attendee:'text',Session:'option',Duration:'option','Pickup desk':'option'};
  const mapped=Object.fromEntries(pairs.map(([k,v])=>[tags[k],v]));
  return ['item','option','text'].every(k=>mapped[k])?mapped:null;
}
async function episode({id,domain,goal,width},env,browser,engine,out){
  const dir=path.join(out,id);fs.mkdirSync(dir);
  const {ctx,page,errors}=await open(browser,domain,width);
  const trace={id,domain,goal,width,status:'budget',steps:[],record_sha256:null,reloaded:false,review:null};
  const started=performance.now(),memory={},seen=new Map();
  try{
    let v=await state(page);
    for(let i=0;i<env.stepLimit;i++){
      const start=performance.now();
      const key=sha(JSON.stringify(v));
      const excluded=[...new Set([...(seen.get(key)||[]),...require('./planner.cjs').maskUnchanged(v,goal)])],history=trace.steps.map(prev);
      const {image,screen}=await shot(page,out);
      const s={before:v,screen,history,excluded:excluded.slice(),queries:[],locations:[],observed:[],method:'none',executed:false};
      trace.steps.push(s);
      const t=performance.now();
      s.a=await decide(engine,goal,v,history,excluded,s.queries);
      s.planner_ms=ms(t);
      const a=s.a;
      const atReview=v.controls.some(c=>c.label==='Confirm'&&c.enabled);
      if(atReview)trace.review=await reviewState(page);
      else trace.review=null;
      let finish=false;
      if(a.kind==='stop'||a.kind==='invalid'){
        trace.status='stop';s.reason=a.kind;finish=true;
      }else if(a.kind==='preview'){
        trace.status=atReview?'preview':'blocked';s.reason='end at review';finish=true;
      }else{
        s.reason=validInput(a,goal,v);
        if(a.kind==='click'&&a.label==='Confirm'){
          s.reason=finalGate(goal,v,memory);
          if(s.reason){trace.status='blocked';finish=true}
        }
        if(!s.reason){
          await act(page,engine,v,a,s,image,width,env.vision);s.executed=true;remember(memory,a,goal);
        }
      }
      const after=await state(page);
      if(s.executed&&sha(JSON.stringify(after))===key)s.reason='no visible change';
      seen.set(key,[...excluded,a.name]);
      s.after=after;s.elapsed_ms=ms(start);v=after;
      assert.deepEqual(errors,[]);
      if(s.executed&&a.label==='Confirm'){
        trace.status='submitted';finish=true;
      }
      if(finish)break;
    }
    trace.elapsed_ms=ms(started);
    trace.final=v;
    if(trace.status!=='submitted')trace.review=await reviewState(page);
    trace.final_screen=(await shot(page,out)).screen;
    const raw=await page.evaluate(()=>localStorage.getItem('result'));
    assert.equal(raw!==null,trace.status==='submitted');
    await page.reload({waitUntil:'load'});
    assert.equal(await page.evaluate(()=>localStorage.getItem('result')),raw);
    if(raw!==null){
      const saved=await reviewState(page);
      assert.deepEqual(saved,JSON.parse(raw));
      assert.equal(await page.locator('h1').innerText(),'Saved');
      fs.writeFileSync(path.join(dir,'record.json'),raw,{flag:'wx'});trace.record_sha256=sha(raw);
    }
    trace.reloaded=true;
    assert.deepEqual(errors,[]);return trace;
  }catch(e){trace.status='error';trace.error=e.stack;throw e}
  finally{trace.elapsed_ms??=ms(started);save(path.join(dir,'trace.json'),trace);await ctx.close()}
}
async function run(mode,dest){
  if(!dest)throw Error('Usage: node suite.cjs <main|preview|order|fresh|extra> <new-run-directory>');
  const m=manifest(mode),dir=path.resolve(dest);
  fs.mkdirSync(path.dirname(dir),{recursive:true});
  fs.mkdirSync(dir);save(path.join(dir,'manifest.json'),m);
  fs.mkdirSync(path.join(dir,'screens'));const engine=new Engines(dir,false);
  const meterFD=fs.openSync(path.join(dir,'gpu.csv'),'wx');
  const meter=spawn('nvidia-smi',['--query-gpu=timestamp,memory.used,memory.total,utilization.gpu','--format=csv,nounits','-lms','500'],{windowsHide:true,stdio:['ignore',meterFD,'ignore']});
  fs.closeSync(meterFD);meter.on('error',e=>console.error(e.message));
  let b;
  try{
    b=await launch();
    const env=await engine.open(true,m.vision);
    save(path.join(dir,'env.json'),{...env,edge:b.version(),node:process.version,playwright:require('playwright/package.json').version});
    let n=0;
    for(const {id,domain,goal,width} of m.episodes){
      const t=await episode({id,domain,goal,width},{vision:m.vision,stepLimit:m.stepLimit},b,engine,dir);
      console.log(++n,id,t.status,t.steps.length,engine.index);
    }
  }finally{await engine.close();if(b)await b.close();meter.kill()}
}
module.exports={run,manifest,episode,prev};
if(require.main===module)run(...process.argv.slice(2)).catch(e=>{console.error(e);process.exitCode=1});
