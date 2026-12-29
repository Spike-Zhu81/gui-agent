'use strict';
// Offline trace audit. Recompute each model request without issuing inference.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {sha,pointToCSS}=require('./engines.cjs');
const {parse}=require('./protocol.cjs');
const {manifest,prev}=require('./suite.cjs');
const {description}=require('./browser.cjs');
const policy=require('./planner.cjs');
const cfg=require('./config.json');
const read=f=>JSON.parse(fs.readFileSync(f,'utf8'));
const pct=(a,n)=>a.length?a.slice().sort((x,y)=>x-y)[Math.ceil(n*a.length)-1]:null;
async function audit(dir,report){
  const m=read(path.join(dir,'manifest.json')),env=read(path.join(dir,'env.json')),rows=read(path.join(report,'details.json'));
  assert.deepEqual(m,manifest(m.mode));assert(!m.cache&&m.vision);
  assert.equal(env.ollama.name,cfg.planner);
  assert.match(env.ollama.digest,/^[a-f0-9]{64}$/);
  assert.match(env.grounder.adapter,/^[a-f0-9]{64}$/);
  const referenceWeights=env.ollama.digest===cfg.ollama_digest&&env.grounder.adapter===cfg.adapter;
  const files=new Set(),screens=new Set(),seen=new Set();
  const calls={planner:0,locator:0},plans=[],latency=[],orders=[],coverage=[];
  const diag={reasons:{},guarded:0,no_change:0,confirmed:0,autonomous:0,decisions:0,first:0,attempted:0,branch_steps:0,independent_order_choices:0,search_input:0,other_text:0};
  function query(q,kind,req){
    assert.equal(q.kind,kind);assert(!q.cached&&!files.has(q.file));assert(/^model-\d+\.json$/.test(q.file));
    assert.equal(q.key,sha(JSON.stringify([kind,req])));
    assert.deepEqual(read(path.join(dir,'inferences',q.file)),{...q,request:req});
    if(kind==='planner'){
      const decoder=req.format.properties.text?policy.parseText:parse;
      assert.deepEqual(decoder(req,q.result.raw),q.result.desired);
    }
    files.add(q.file);calls[kind]++;
  }
  function image(file,w){
    const h=path.parse(file).name;
    assert.match(h,/^[a-f0-9]{64}$/);assert.equal(file,'screens/'+h+'.png');
    const data=fs.readFileSync(path.join(dir,file));
    assert.equal(sha(data),h);assert.equal(data.readUInt32BE(16),w);assert.equal(data.readUInt32BE(20),824);
    screens.add(h);return h;
  }
  assert.equal(rows.length,m.episodes.length);
  for(const [i,r] of rows.entries()){
    const e=m.episodes[i];
    const file=path.join(dir,e.id,'trace.json'),t=read(file);
    assert.equal(e.id,r.id);assert.equal(t.id,e.id);assert.equal(t.width,e.width);assert.equal(e.domain,t.domain);
    assert.equal(r.trace_sha256,sha(fs.readFileSync(file)));
    assert.equal(t.goal,e.goal);assert.equal(t.domain,e.domain);assert(t.reloaded);
    assert(t.steps.length&&t.steps.length<=m.stepLimit);
    image(t.final_screen,t.width);
    const memory={},history=[],done=new Map(),forms=[],tags=new Set();
    let nav=0,modal=0,scrolled=0,probes=0;
    for(const [j,s] of t.steps.entries()){
      if(j)assert.deepEqual(s.before,t.steps[j-1].after);
      const v=s.before;
      const h=image(s.screen,t.width);
      const k=sha(JSON.stringify(v));
      const excluded=[...new Set([...(done.get(k)||[]),...policy.maskUnchanged(v,t.goal)])];
      assert.deepEqual(s.excluded,excluded);assert.deepEqual(s.history,history);
      const pending=s.queries.slice();
      const engine={store:async(kind,req)=>{const q=pending.shift();query(q,kind,req);return q}};
      const log=[],a=await policy.decide(engine,t.goal,v,history,excluded,log);
      assert.equal(pending.length,0);assert.deepEqual(a,s.a);assert.deepEqual(s.queries,log);
      const decision=log.filter(q=>q.result.desired?.next).at(-1);
      if(a.kind!=='invalid')assert.equal(decision.result.desired.next,a.name);
      plans.push(s.planner_ms);latency.push(s.elapsed_ms);
      assert(s.before.path.startsWith('/'+e.domain+'/')&&s.after.path.startsWith('/'+e.domain+'/'));
      const options=policy.choices(v).filter(x=>!excluded.includes(x.name)&&!['preview','stop'].includes(x.kind));
      diag.decisions++;
      if(new Set(options.map(x=>x.label||x.name)).size>=2)diag.branch_steps++;
      if(options.some(x=>x.kind==='type'&&x.input==='text')&&options.some(x=>x.kind==='select')&&!v.controls.some(x=>x.value))diag.independent_order_choices++;
      if(s.reason)diag.reasons[s.reason]=(diag.reasons[s.reason]||0)+1;
      const final=a.kind==='click'&&a.label==='Confirm';
      const gate=final?policy.finalGate(t.goal,v,memory):policy.validInput(a,t.goal,v);
      if(['preview','stop','invalid'].includes(a.kind))assert(!s.executed);
      else if(gate){assert(!s.executed);assert.equal(s.reason,gate);diag.guarded++}
      else assert(s.executed);
      if(s.executed){
        if(s.reason==='no visible change')diag.no_change++;
        diag.autonomous++;
        if(s.before.path!==s.after.path)nav++;
        if(s.before.popup&&a.kind==='click')modal++;
        if(a.kind==='scroll'){
          assert.equal(s.method,'wheel');assert((s.after.scroll-s.before.scroll)*a.value>0);scrolled++;
          assert(!s.locations.length);
        }else{
          const control=v.controls.filter(c=>c.enabled&&c.label===a.label);assert.equal(control.length,1);
          assert.equal(description(control[0]),s.instruction);
          const [first,again]=s.locations;
          const req={sha256:h,instruction:s.instruction,first:null,adapter:env.grounder.adapter};
          query(first,'locator',req);
          assert.deepEqual(s.first_css,pointToCSS(first.result.point,t.width,824));
          const retry=s.first_label!==a.label&&!!s.first_css;
          diag.attempted++;seen.add(first.key);
          assert.equal(s.locations.length,retry?2:1);
          if(retry){
            query(again,'locator',{...req,first:first.result.point});
            assert.deepEqual(s.second_css,pointToCSS(again.result.point,t.width,824));
          }
          const method=s.first_label===a.label?'first':retry&&s.second_label===a.label?'zoom':'fallback';
          assert.equal(s.method,method);if(method==='first')diag.first++;
          if(method!=='fallback')assert.deepEqual(s.css,method==='first'?s.first_css:s.second_css);
          const evt=s.observed.filter(x=>x.event===({click:'click',type:'input',select:'change'})[a.kind]).at(-1);
          assert.equal(evt.label,a.label);
          if(a.kind!=='click')assert.equal(evt.value,a.value);
          if(a.kind==='type'&&a.input==='search'){diag.search_input++;tags.add('search_input')}
          if(a.kind==='type'&&a.input==='text'){diag.other_text++;forms.push('type');tags.add('text')}
          if(a.kind==='select'){forms.push('select');tags.add('select')}
          if(a.label==='Search')tags.add('search_click');
          if(final){diag.confirmed++;assert(!gate);assert.equal(j,t.steps.length-1)}
        }
        policy.remember(memory,a,t.goal);
      }else{assert.equal(s.locations.length,0);assert(!s.observed.length)}
      if(s.queries.length>1)probes++;
      history.push(prev(s));done.set(k,[...excluded,a.name]);
    }
    assert.deepEqual(t.final,t.steps.at(-1).after);
    if(nav)tags.add('navigation');if(modal)tags.add('popup');if(scrolled)tags.add('scroll');
    const firstType=forms.indexOf('type'),firstSelect=forms.indexOf('select');
    const observed=firstType<0||firstSelect<0?'incomplete':firstType<firstSelect?'type-first':'select-first';
    const order_ok=['order','extra','fresh'].includes(m.mode)?observed===e.style:null;
    orders.push({id:e.id,observed,order_ok,success:r.success,forms});
    coverage.push({id:e.id,success:r.success,domain:e.domain,tags:[...tags],nav,modal,scrolled,probes});
  }
  const gpu=fs.readFileSync(path.join(dir,'gpu.csv'),'utf8').split('\n').map(l=>Number(l.split(',')[1])).filter(n=>n>0);
  assert.equal(files.size,fs.readdirSync(path.join(dir,'inferences')).length);
  assert.equal(screens.size,fs.readdirSync(path.join(dir,'screens')).length);
  const data={mode:m.mode,referenceWeights,calls,unique_screens:screens.size,unique_first_inputs:seen.size,peak_board_mib:gpu.length?Math.max(...gpu):null,
    planner_p50:pct(plans,.5),step_p50:pct(latency,.5),step_p95:pct(latency,.95),...diag,
    order_ok:orders.filter(x=>x.order_ok).length,order_and_outcome:orders.filter(x=>x.order_ok&&x.success).length,orders,coverage};
  data.strict_successes=orders.filter(x=>x.success&&x.order_ok!==false).length;
  fs.writeFileSync(path.join(report,'audit.json'),JSON.stringify(data,null,2)+'\n',{flag:'wx'});
  console.log('strict passes',data.strict_successes,'of',orders.length,'reference weights',referenceWeights);
  console.log('checked',data.mode,orders.length,calls,screens.size,'screens',diag.decisions,'decisions');
}
if(require.main===module)audit(...process.argv.slice(2)).catch(e=>{console.error(e);process.exitCode=1});
