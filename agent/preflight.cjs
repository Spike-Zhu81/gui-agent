'use strict';
// Manual control paths only for fixture preflight. Not imported by the agent.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {launch,open,state,act}=require('./browser.cjs');
const paths=[
 ['library',[['Search books','Ocean'],'Search','Ocean Atlas',['Pickup desk','West'],['Reader name','Tester'],'Review','Confirm']],
 ['lab',['Dismiss',['Project code','DEV-555'],['Duration','60 min'],'Browse equipment',1,'Thermal camera','Confirm']],
 ['events',[1,'Clay studio','Continue',['Session','Morning'],['Attendee','Tester'],'Review','Confirm']],
 ['events',[['Find workshops','Paper'],'Search','Paper craft','Continue',['Attendee','Tester'],['Session','Afternoon'],'Review','Confirm']]
];
async function main(dest){
 fs.mkdirSync(dest);const b=await launch();
 try{
  for(const w of [980,1400])for(const [ix,[site,seq]] of paths.entries()){
   const {page,ctx,errors}=await open(b,site,w);
   try{
    let i=0;
    for(const x of seq){
      const v=await state(page);
      const snap=path.join(dest,site+'-'+ix+'-'+w+'-'+i+'.png');
      if((!i||v.popup||v.scroll||v.controls.some(c=>c.label==='Confirm'))&&w===980)await page.screenshot({path:snap});
      const [label,value]=Array.isArray(x)?x:[x];
      const c=v.controls.find(c=>c.label===label);
      if(x!==1)assert(c?.enabled,JSON.stringify({site,w,x,v}));
      if(!i&&v.down)assert(!v.controls.some(o=>o.label==='Clay studio'));
      if(label==='Confirm')console.log(site,w,v.text.slice(-155));
      const a=x===1?{kind:'scroll',value:1}:{kind:c.kind==='button'?'click':c.kind==='select'?'select':'type',label,value};
      await act(page,null,v,a,{locations:[]},null,w,false);
      i++;
    }
    await page.reload();const raw=await page.evaluate(()=>localStorage.getItem('result'));
    assert(raw);assert((await state(page)).text.includes('Saved'));assert.deepEqual(errors,[]);
   }finally{await ctx.close()}
  }
 }finally{await b.close()}
}
main(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1});
