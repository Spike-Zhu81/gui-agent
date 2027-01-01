'use strict';
// Offline scoring only. No model output or runtime file is read by this module.
// Every accepted next action has an executable witness finishing in exactly t.min steps.
const {tasks}=require('./tasks.cjs');
const assert=require('node:assert/strict');

// Independent label review, in chronological probe order (one row per workflow).
// Alternatives joined by | preserve the shortest path. Indices are matched from visible labels.
const reviewed={
 a01:['Post record','Open H27|Open H30|Open H98|Open H46|Open H59','Post record','Support','Post record'],
 a02:['Post record','Inspect','Pass','Open Q17|Open Q82','Post record'],
 a03:['Post record','Open F73|Open F81|Open F40|Open F19|Open F60','Post record','Purge','Post record'],
 a04:['Post record','Cart','Standard','Post record','Review batch'],
 a05:['Post record','Internal','Post record','Byline','Post record'],
 a06:['Post record','Routine','Routine','Electrical','Post record'],
 a07:['Decline','Too late','Accept','Accept','Post record'],
 a08:['Post record','Excess','Post record','Short','Review batch'],
 a09:['Post record','Open D47','Wide tray','Post record','Review batch'],
 a10:['Post record','Open T18','Post record','Single tug','Post record'],
 b01:['Return to directory','Inspect Pixel|Inspect Unity|Inspect Dwell','Return to directory','Select Ridge','Enter Sun'],
 b02:['Return to directory','Pin BK40','Inspect UX39|Inspect SM62','Return to directory','Enter Blue'],
 b03:['Return to directory','Inspect Sol|Inspect Vela|Inspect Vale','Return to directory','Compare pinned','Enter May'],
 b04:['Return to index','Search D4|Search M6','Log French','Return to index','Review ledger'],
 b05:['Return to index','Search DV3|Search IS7','Return to index','Log 4','Return to index'],
 b06:['Choose 18','Look up W5','Look up W3','Open LC2','Return to requests'],
 b07:['Choose Inspection','Record value','Record value','Record value','Return to requests'],
 b08:['Choose 10:30','Look up West','Look up North','Open Band','Return to requests'],
 b09:['Return to providers','Inspect Drift|Inspect Oasis|Inspect Fjord','Return to providers','Compare shortlist','Select Oasis'],
 b10:['Return to index','Log hold','Log request','Search New|Search Old','Return to index'],
 c01:['Mono','Next','Next','Next','Friday'],
 c02:['EUR','Next','Email','Next','Once'],
 c03:['Push','Next','Next','Next','Pilot'],
 c04:['Apply','10 seats|15 seats|20 seats','Edit Renewal|Edit Support','Apply','Apply'],
 c05:['Apply','Pickup','Edit Daily cap|Edit Counter','Apply','Apply'],
 c06:['Apply','Project','Edit Device|Edit Authentication','Apply','Apply'],
 c07:['Confirm time','Confirm time','11:10','Confirm time','Review calendar'],
 c08:['Confirm time','Confirm time','11:45','10:50','Confirm time'],
 c09:['Enable Badge','Apply pair','Retry connection','Enable French','Apply pair'],
 c10:['Enable Runner','Enable Water','Enable Time','Manage Volunteer','Review profile']
};
function annotate(t,s,step,pick){
 const options=t.view(s).actions;
 const ref=t.oracle(s);
 const choices=new Set(ref);
 let note='满足目标且保持最短路径的唯一操作';
 if(t.family==='Inbox'&&!s.open&&!s.review){
   const posted=new Set(s.ledger.map(([id])=>id));
   options.forEach((a,j)=>{if(a.startsWith('Open ')&&!posted.has(a.slice(5)))choices.add(j)});
   note='未处理的记录可以按任意顺序打开，已提交项不重复打开';
 }else if(t.id==='c04'&&step===8){
   assert(!s.revision&&s.state==='edit'&&s.i===2&&!s.edit);
   options.forEach((a,j)=>{if(/^\d+ seats$/.test(a))choices.add(j)});
   note='首次席位会被强制清空。三种选择均能最短完成，仅 15 seats 符合当时的指令';
 }else if(t.family==='Appointment board'&&s.stage==='select'&&!s.notice&&options.includes('10:30')){
   // No frozen sample is a pre-refresh forced selection. All choices would
   // trigger an identical notice there. Never apply this to a post-refresh sample.
   for(const i of options.keys()){
     if(t.move(s,i).stage==='changed')choices.add(i);
   }
   if(choices.size>1)note='任意时间均触发相同的强制刷新';
 }else if(t.family==='Appointment board'&&s.stage==='select'&&s.notice){
   note='时间已刷新，按当前可用时间和预约约束选取';
 }else if(ref.length>1){
   note=({'linked-records':'任选一项已解锁且尚未登记的关联记录',
     'quote-handoff':'任选一份尚未收录的报价',
     'revised-tariffs':'任选一家尚未入围的供应商',
     'Revised workspace':'待设置的分区可以按任意顺序编辑'})[t.family]||'多种先后次序均可最短完成';
 }
 const valid=[...choices].sort((a,b)=>a-b);
 assert(valid.length&&valid.every(j=>Number.isInteger(j)&&j>=0&&j<options.length));
 assert.deepEqual(valid.map(i=>options[i]).sort(),reviewed[t.id][pick].split('|').sort(),t.id+' step '+step);
 return {id:t.id,step,options,valid,note};
}
function probes(){
 const rows=[];
 for(const t of tasks){
   let s=t.init();
   const samples=[1,3,5,7,9].map(f=>Math.floor(f*t.min/10));
   for(let i=0;i<t.min;i++){
     const k=samples.indexOf(i);
     if(k>=0){
       const row=annotate(t,s,i+1,k);
       rows.push(row);
       for(const option of row.valid){
         let next=t.move(s,option);
         for(let j=i+1;j<t.min;j++){
           assert(!t.grade(next).done,t.id+' early terminal');
           // The overwritten field is deliberately not corrected before the first review.
           let idx;
           if(t.id==='c04'&&i===7&&!next.revision){
             if(j===8)idx=t.view(next).actions.indexOf('Apply');
             else if(next.state==='board'){
               const a=t.view(next).actions;
               idx=next.v.every(Boolean)?a.indexOf('Review changes'):t.oracle(next).find(i=>a[i]!=='Edit Seats');
             }
           }
           if(idx===undefined)idx=t.oracle(next)[0];
           assert(idx>=0);next=t.move(next,idx);
         }
         assert(t.grade(next).ok,t.id+' no shortest continuation at '+(i+1)+' using '+row.options[option]);
       }
     }
     s=t.move(s,t.oracle(s)[0]);
   }
   assert(t.grade(s).ok);
 }
 assert.equal(rows.length,150);
 return rows;
}
module.exports=probes;
if(require.main===module){
 const rows=probes();
 const stats=x=>({n:x.length,choices:x.reduce((a,r)=>a+r.options.length,0),valid:x.reduce((a,r)=>a+r.valid.length,0),
   multiple:x.filter(r=>r.valid.length>1).length,all_valid:x.filter(r=>r.valid.length===r.options.length).length,
   uniform_chance:x.reduce((a,r)=>a+r.valid.length/r.options.length,0)/x.length});
 console.log(JSON.stringify({all:stats(rows),a:stats(rows.slice().filter(r=>r.id[0]==='a')),b:stats(rows.filter(r=>r.id[0]==='b')),c:stats(rows.filter(r=>r.id[0]==='c'))},null,2));
}
