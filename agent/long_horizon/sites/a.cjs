'use strict';
// Ten back-office workflows. Only view() surfaces operational data.
// The answer map is isolated from transitions. Completion checks use the final ledger.
const assert=require('node:assert/strict');
const tasks=[];
function build(id,title,zh,style,goal,fields,rows,first,second=null,branch=null,order=null){
 const count=rows.length, labels=rows.map(x=>x[0]);
 const one=style==='Inbox', two=style==='Two-axis', split=style==='Exception', rank=style==='Dispatch';
 const expected=(order||labels).map(k=>{const [key,,x,y]=rows[labels.indexOf(k)];return [key,first[x],y===undefined?null:second[y]]});
 assert.equal(new Set(labels).size,count);
 assert.equal(new Set(expected.map(r=>r[0])).size,count);
 for(const [key,x,y] of expected){
  assert(first.includes(x));
  assert.equal(two||split&&x===branch,!!y);
  if(y)assert(second.includes(y));
 }
 const extras=split?expected.filter(r=>r[2]).length:0;
 const min=(split?count*2+extras:count*3)+2;
 const bound=one||rank?count+' records x (open, route, post) + review + finalize':
    two?count+' records x (one choice per axis and one post) + review + finalize':
    count+' records x (route, post) + '+extras+' mandatory exception reasons + review + finalize';
 const seed=Number(id.slice(1));
 const init=()=>({ledger:[],open:one||rank?null:labels[0],x:null,y:null,review:false,done:false});
 const fmt=r=>r.filter(v=>v!==null).join(' / ');
 const which=(s,k=s.open)=>s.ledger.find(r=>r[0]===k);
 function grade(s){
   const good=expected.filter((r,i)=>JSON.stringify(one?which(s,r[0]):s.ledger[i])===JSON.stringify(r)).length;
   const ok=s.done&&good===count&&s.ledger.length===count;
   return {done:s.done,ok,progress:(good+Number(ok))/(count+1),
     reason:ok?'':s.done?'Final ledger mismatch':good<s.ledger.length?'Incorrect record or sequence':'Incomplete batch'};
 }
 const needsSecond=s=>two||(split&&s.x===branch);
 const next=s=>expected.find(r=>!which(s,r[0]));
 const get=(s)=>{
   const left=count-s.ledger.length;
   const header='Posted '+s.ledger.length+' of '+count+'. ';
   const screen=(page,text,actions)=>{
    const p=actions.length?(seed*3+s.ledger.length*5+(s.x?1:0)+(s.y?2:0))%actions.length:0;
    return {page,text,actions:actions.slice(p).concat(actions.slice(0,p))};
   };
   if(s.review||s.done){
     const rows=s.ledger.map(fmt);
     return screen(s.done?'Batch finalized':'Batch review',header+'Posted records in order\n'+rows.join('\n'),
       s.done?[]:['Finalize batch',one?'Return to inbox':'Undo last post']);
   }
   if(!s.open){
     let queue=rows.filter(([k])=>one||!which(s,k));
     const options=queue.map(([k])=>'Open '+k);
     if(!left) options.push('Review batch');
     if(!one&&s.ledger.length)options.push('Undo last post');
     return screen(rank?'Unassigned jobs':'Record inbox',header+fields+'\n'+queue.map(([k,t])=>k+' | '+t+(which(s,k)?' | posted '+which(s,k)[1]:'')).join('\n'),options);
   }
   const [key,info]=rows[labels.indexOf(s.open)];
   const detail=header+'Record '+key+'\n'+fields+'\n'+info+'\n';
   const back=one||rank?'Back to list':s.ledger.length?'Undo last post':null;
   if(!s.x) return screen('Route '+key,detail+'Choose a route.',first.concat(back?[back]:[]));
   if(needsSecond(s)&&!s.y)return screen('Details for '+key,detail+'Selected '+s.x+'. Choose '+(split?'a reason.':'the second attribute.'),second.concat('Change route'));
   return screen('Check '+key,detail+'Selected '+fmt([s.x,s.y])+'. Post to this batch?', ['Post record','Change route'].concat(s.y?['Change detail']:[]));
 };
 function move(s,i){
   const a=get(s).actions[i]; assert(a);
   const t=structuredClone(s);
   if(a==='Finalize batch') t.done=true;
   else if(a==='Review batch')t.review=true;
   else if(a==='Return to inbox')t.review=false;
   else if(a==='Undo last post'){
     const [k]=t.ledger.pop(); Object.assign(t,{review:false,open:rank?null:k,x:null,y:null});
   }
   else if(a==='Back to list')t.open=null;
   else if(a.startsWith('Open '))t.open=a.slice(5);
   else if(a==='Change route'){t.x=t.y=null}
   else if(a==='Change detail')t.y=null;
   else if(a==='Post record'){
     t.ledger=t.ledger.filter(r=>r[0]!==s.open).concat([[s.open,s.x,s.y]]);
     t.x=t.y=null;
     t.open=one||rank?null:labels[t.ledger.length]||null;
   }
   else if(!s.x)t.x=a;
   else t.y=a;
   return t;
 }
 const oracle=s=>{
   if(s.done)return [];
   const actions=get(s).actions;
   const target=expected.find(r=>r[0]===s.open);
   const missing=next(s);
   let want;
   if(s.review)want='Finalize batch';
   else if(!s.open)want=missing?'Open '+missing[0]:'Review batch';
   else if(!s.x)want=target[1];
   else if(needsSecond(s)&&!s.y)want=target[2];
   else want='Post record';
   const i=actions.indexOf(want);assert(i>=0,id+' '+want);return [i];
 };
 tasks.push({id,title,zh,family:style,goal:goal+' Post each record. When all are posted, review and finalize the batch.',min,bound,init,view:get,move,grade,oracle});
}
build('a01','Signal Helpdesk','客服工单分流','Inbox',
 'Open every ticket. Route lockouts to Access, duplicate charges to Billing, and everything else to Support. A lockout always takes priority.',
 'Issue',[
 ['H41','Cannot sign in, locked out',0],['H68','Charged twice',1],['H27','Blank reports',2],
 ['H30','Lockout and duplicate charge',0],['H98','Charged twice on Friday',1],['H46','Wrong screen size',2],['H59','Cannot find export menu',2]
 ],['Access','Billing','Support']);
build('a02','Precision Works','轴套批次质检','Inbox',
 'Open each lot. Choose Inspect for missing measurements. Otherwise choose Pass for widths from 48 to 52 mm inclusive, and Reject for the rest.',
 'Measured width in mm',[
 ['Q37','52',1],['Q45','53',2],['Q21','missing',0],['Q93','47',2],['Q16','48',1],
 ['Q86','49',1],['Q17','missing',0],['Q82','51',1]
 ],['Inspect','Pass','Reject']);
build('a03','Civic Archive','市政档案留存','Inbox',
 'Open each archive file. A legal hold requires Freeze even if expired. With no hold, choose Purge only when the retention year is earlier than 2026. Keep all other files.',
 'Retention year | Legal hold',[
 ['F84','2026 | no',2],['F12','2019 | yes',0],['F73','2027 | no',2],['F81','2025 | no',1],
 ['F40','2028 | yes',0],['F19','2009 | no',1],['F60','2026 | yes',0]
 ],['Freeze','Purge','Keep']);
build('a04','Station Parcel Desk','包裹分拣与防护','Two-axis',
 'Choose Belt for parcels up to and including 12 kg, Cart for heavier ones. Use Padding for glass or ceramic contents, and Standard for all others.',
 'Mass | Contents',[
 ['P15','12 kg | glass',0,0],['P36','19 kg | books',1,1],['P97','22 kg | ceramic',1,0],
 ['P32','8 kg | textiles',0,1],['P70','11 kg | tools',0,1],['P14','13 kg | glass',1,0]
 ],['Belt','Cart'],['Padding','Standard']);
build('a05','Gallery Rights','图库授权与署名','Two-axis',
 'For each photo select Public only if its license is active AND consent is granted. Otherwise choose Internal. Separately, select Byline for a named artist and Anonymous for an unknown artist.',
 'License | Consent | Artist',[
 ['M42','active | denied | Eko',1,0],['M57','active | granted | unknown',0,1],
 ['M21','expired | granted | unknown',1,1],['M48','active | granted | Mira',0,0],
 ['M51','expired | denied | Tao',1,0],['M02','active | granted | Zoe',0,0],
 ['M87','active | denied | unknown',1,1]
 ],['Public','Internal'],['Byline','Anonymous']);
build('a06','Repair Dispatch','维修工种与响应时限','Two-axis',
 'Route leak reports to Plumbing, wiring to Electrical, and doors to Carpentry. For priority choose Urgent if access is blocked OR at least three units are affected. Otherwise choose Routine.',
 'Problem | Access | Units affected',[
 ['R25','leak | clear | 3',0,0],['R63','door | blocked | 1',2,0],['R17','wiring | clear | 2',1,1],
 ['R50','leak | clear | 1',0,1],['R42','door | clear | 2',2,1],['R73','wiring | blocked | 5',1,0],
 ['R16','wiring | clear | 4',1,0],['R11','door | blocked | 2',2,0]
 ],['Plumbing','Electrical','Carpentry'],['Urgent','Routine']);
build('a07','Outlet Returns','退货例外审批','Exception',
 'Accept a return with a receipt within 30 days inclusive. Otherwise Decline and select a reason. No receipt takes priority over Too late.',
 'Days elapsed | Receipt',[
 ['V64','30 | yes',0],['V25','17 | no',1,0],['V82','33 | yes',1,1],
 ['V10','40 | no',1,0],['V90','24 | yes',0],['V11','31 | yes',1,1],
 ['V21','4 | yes',0],['V83','7 | no',1,0]
 ],['Accept','Decline'],['No receipt','Too late'],'Decline');
build('a08','Invoice Control','应收账款对账','Exception',
 'Choose Matched for equal amounts. For unequal amounts choose Dispute. Mark Short if the received amount is lower than billed, Excess if higher. When no payment appears use Dispute with Missing.',
 'Amount billed | Amount received',[
 ['N47','50 | 45',1,0],['N29','75 | 75',0],['N62','40 | 60',1,1],
 ['N93','83 | none',1,2],['N21','90 | 90',0],['N71','110 | 101',1,0],['N16','55 | 55',0]
 ],['Matched','Dispute'],['Short','Excess','Missing'],'Dispute');
build('a09','Scan Lab','底片扫描排程','Dispatch',
 'Open and post jobs in ascending deadline order, earliest first. Break ties by smaller frame count first. Choose Wide tray for wide negatives and Slim tray for narrow ones.',
 'Deadline | Frames | Format',[
 ['D62','12:00 | 15 | narrow',1],['D18','09:30 | 10 | wide',0],['D95','11:00 | 30 | wide',0],
 ['D47','10:00 | 18 | narrow',1],['D06','09:30 | 8 | narrow',1],['D42','11:00 | 7 | wide',0]
 ],['Wide tray','Slim tray'],null,null,['D06','D18','D47','D42','D95','D62']);
build('a10','Port Tugs','港口拖轮派工','Dispatch',
 'Open and post all distress vessels before routine vessels. Within each group use decreasing draft, deepest first. Route drafts above 7 m to Twin tug and all others to Single tug.',
 'Status | Draft',[
 ['T58','routine | 9 m',0],['T18','distress | 4 m',1],['T63','routine | 7 m',1],
 ['T94','distress | 8 m',0],['T10','distress | 7 m',1],['T32','routine | 5 m',1],
 ['T82','routine | 8 m',0]
 ],['Twin tug','Single tug'],null,null,['T94','T10','T18','T58','T82','T63','T32']);
module.exports=tasks;
