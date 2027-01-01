'use strict';
// The application makes all decisions manually selectable. Only grade() and oracle()
// know whether the recorded entries satisfy the business request.
function task(n,title,zh,family,goal,min,bound,initial,screen,score){
 const id='b'+String(n).padStart(2,'0');
 function draw(s){
   if(s.ended)return {page:'Local receipt',text:'Report sealed. '+s.ticket,buttons:[]};
   const [page,text,buttons]=screen(s);
   const k=(n*7+s.page.length+text.length)%buttons.length;
   return {page,text,buttons:buttons.slice(k).concat(buttons.slice(0,k))};
 }
 return {id,title,zh,family,goal,min,bound,init:()=>Object.assign({ended:false,page:'index',ticket:''},initial()),
   view(s){const {page,text,buttons}=draw(s);return {page,text,actions:buttons.map(b=>b[0])}},
   move(s,i){const out=structuredClone(s);draw(s).buttons[i][1](out);return out},
   grade(s){const [got,total]=score(s),ok=s.ended&&got===total;
     return {done:s.ended,ok,progress:(got+Number(ok))/(total+1),reason:ok?'':s.ended?'Incorrect sealed report':'Report not sealed'}},
   oracle(s){return draw(s).buttons.flatMap((b,i)=>b[2]?[i]:[])}
 };
}
function go(label,page,optimal=false){return [label,t=>t.page=page,optimal]}
const seal=(ticket)=>['Seal report',t=>{t.ended=true;t.ticket=ticket},true];
// A quote must be pinned manually. No check on which quote or routing codes are selected.
function quote(n,title,zh,rule,rows,winner,fields){
 const N=rows.length,F=fields.length,chosen=rows.find(x=>x[0]===winner),min=3*N+F+5;
 const goal='Inspect and pin every quote in the directory. Return to the directory after each. Open comparison and '+rule+' Copy each routing field from the selected quote into the handoff, then review and seal the report.';
 const describe=r=>r[0]+' | '+r[1];
 const routing=r=>fields.map((f,i)=>f+' '+r[2][i]).join(' / ');
 return task(n,title,zh,'quote-handoff',goal,min,'Each of '+N+' quotes needs open, pin and return. Compare, select, start handoff, enter '+F+' fields, review and seal.',
 ()=>({pins:[],row:0,pick:null,vals:[]}),s=>{
   const summary='Pinned '+s.pins.length+'/'+N+': '+s.pins.map(i=>rows[i][0]).join(', ');
   const r=rows[s.row],sel=rows[s.pick];
   switch(s.page){
    case 'index':return ['Quote directory',summary,[
     ...rows.map(([name],i)=>['Inspect '+name,t=>{t.row=i;t.page='quote'},!s.pins.includes(i)]),
     go('Compare pinned','comparison',s.pins.length===N)]];
    case 'quote':return ['Quote detail',describe(r)+'\n'+summary,[
     ['Pin '+r[0],t=>{if(!t.pins.includes(t.row))t.pins.push(t.row)},!s.pins.includes(s.row)],
     go('Return to directory','index',s.pins.includes(s.row))]];
    case 'comparison':return ['Quote comparison',s.pins.map(i=>describe(rows[i])).join('\n')||'No quotes pinned.',[
     ...s.pins.map(i=>['Select '+rows[i][0],t=>{t.pick=i;t.vals=[];t.page='selected'},rows[i][0]===winner]),go('Directory','index')]];
    case 'selected':return ['Handoff source',describe(sel)+'\n'+routing(sel),[go('Start handoff','entry',true),go('Change quote','comparison')]];
    case 'entry':{
     const j=s.vals.length;
     return ['Routing / '+fields[j],routing(sel)+'\nCopied: '+s.vals.join(' ')+'\nEnter '+fields[j],[
       ...[...new Set(rows.map(a=>a[2][j]))].map(v=>['Enter '+v,t=>{t.vals.push(v);if(t.vals.length===F)t.page='ready'},v===sel[2][j]]),
       go('Change quote','comparison')]];
    }
    case 'ready':return ['Handoff prepared',sel[0]+' / '+s.vals.join(' '),[go('Review report','review',true),go('Choose again','comparison')]];
    case 'review':return ['Handoff review',summary+'\n'+sel[0]+' / '+s.vals.join(' '),[seal(sel[0]+' / '+s.vals.join(' ')),go('Edit quote','comparison')]];
   }
 },s=>[s.pins.length+Number(rows[s.pick]?.[0]===winner)+s.vals.filter((v,i)=>v===chosen[2][i]).length,N+F+1]);
}
// Directed record lookup. The reference edges and fields are visible only on record pages.
function trail(n,title,zh,kind,field,rows){
 const N=rows.length,ids=rows.map(r=>r[0]);
 return task(n,title,zh,'linked-records','Start at '+ids[0]+'. Search each '+kind+' referenced by Next links. Logging unlocks those searches. At each record log its '+field+' then return. Cover all branches, including records with no further links. Keep one ledger entry per record, review the ledger and seal the report.',3*N+2,
 N+' distinct records each require search, log and return. Review and seal add two.',
 ()=>({logs:{},row:0}),s=>{
   const ledger=Object.entries(s.logs).map(([a,b])=>a+'='+b).join(', ')||'empty';
   const r=rows[s.row],frontier=[ids[0],...Object.keys(s.logs).flatMap(id=>rows[ids.indexOf(id)][3])].filter(id=>!(id in s.logs));
   if(s.page==='index')return [kind+' index','Ledger: '+ledger+'\nLinks from logged entries: '+Object.keys(s.logs).map(id=>id+' > '+(rows[ids.indexOf(id)][3].join(' + ')||'end')).join(' / '),[
     ...ids.filter(id=>frontier.includes(id)||id in s.logs).map(id=>['Search '+id,t=>{t.row=ids.indexOf(id);t.page='record'},frontier.includes(id)]),go('Review ledger','review',!frontier.length)]];
   if(s.page==='record')return [kind+' / '+r[0],r[1]+'\nNext: '+(r[3].join(' and ')||'none')+'\nLogged: '+(s.logs[r[0]]||'empty'),[
     ...r[4].map(v=>['Log '+v,t=>{t.logs[r[0]]=v},v===r[2]&&s.logs[r[0]]!==v]),
     go('Return to index','index',s.logs[r[0]]===r[2])]];
   return ['Ledger review',ledger,[seal(ledger),go('Edit ledger','index')]];
 },s=>[rows.filter(r=>s.logs[r[0]]===r[2]).length,N]);
}
// Two registers joined on a visible reference. Source and destination must both be right.
function join(n,title,zh,rule,src,dst){
 const N=src.length;
 return task(n,title,zh,'register-match','Process every request. Open one request and look up its Reference in the partner register. '+rule+' Record the value and return to requests. After matching all requests, review and seal the report.',5*N+2,
 N+' requests need open, look up reference, choose value, record and return. Add review and seal.',
 ()=>({links:{},row:0,dest:0,value:null}),s=>{
   const [id,ref,detail,answer]=src[s.row],d=dst[s.dest];
   const list=Object.entries(s.links).map(([k,[r,v]])=>k+' > '+r+' / '+v).join(', ')||'none';
   const request=id+' | '+detail+' | Reference '+ref;
   switch(s.page){
    case 'index':return ['Requests', 'Matched: '+list,[
      ...src.map(([k],i)=>['Open '+k,t=>{t.row=i;t.page='source'},!s.links[k]]),go('Review matches','review',Object.keys(s.links).length===N)]];
    case 'source':return ['Request detail',request,[
      ...dst.map(([k],i)=>['Look up '+k,t=>{t.dest=i;t.page='partner'},k===ref]),go('Cancel','index')]];
    case 'partner':return ['Partner register / '+d[0],request+'\n'+d[1],[
      ...d[2].map(v=>['Choose '+v,t=>{t.value=v;t.page='draft'},v===answer&&d[0]===ref]),go('Back to request','source')]];
    case 'draft':return ['Match draft',request+'\nSelected '+d[0]+' / '+s.value,[
      ['Record value',t=>{t.links[id]=[d[0],s.value];t.page='recorded'},true],go('Revise','source')]];
    case 'recorded':return ['Entry recorded','Matched: '+list,[go('Return to requests','index',true),go('Revise entry','source')]];
    case 'review':return ['Review matches',list,[seal(list),go('Edit matches','index')]];
   }
 },s=>[src.filter(([k,r,_,v])=>s.links[k]?.[0]===r&&s.links[k]?.[1]===v).length,N]);
}
module.exports=[
quote(1,'Arcadia Expo Build','展区搭建委托',
 'select the cheapest bid with area at least 32 m2 and delivery by day 6.',[
 ['Maple','29 m2, day 5, $5300',['Bay3','AM','Elm']],['Ridge','34 m2, day 6, $6800',['Bay2','PM','Sun']],
 ['Pixel','36 m2, day 4, $7350',['Bay8','AM','Sky']],['Unity','32 m2, day 7, $6050',['Bay7','PM','Bee']],
 ['Dwell','30 m2, day 3, $6500',['Bay4','Noon','Fog']]],'Ridge',['Dock','Shift','Crew']),
quote(2,'Aero Link Rebooking','航班中转改签',
 'select the earliest arrival with at least 50 minutes to transfer. Exclude standby fares.',[
 ['TL73','arrive 14:20, transfer 65 min, standby',['B9','Red']],['BK40','arrive 15:05, transfer 70 min, firm',['F6','Teal']],
 ['UX39','arrive 13:40, transfer 45 min, firm',['C4','Navy']],['AJ21','arrive 14:35, transfer 50 min, firm',['D3','Blue']],
 ['SM62','arrive 18:10, transfer 80 min, firm',['B2','Gray']],['HU09','arrive 14:05, transfer 35 min, firm',['A8','Lime']]],'AJ21',['Gate','Bag lane']),
quote(3,'Green Bean Collective','咖啡豆采购选品',
 'select the organic lot with the highest cup score among lots of 80 kg or more. Break ties by lower price.',[
 ['Arbor','organic, 100 kg, score 91, $960',['L4','May']],['Sol','organic, 75 kg, score 94, $915',['C6','Apr']],
 ['Rio','organic, 80 kg, score 91, $980',['U8','Jun']],['Vela','standard, 120 kg, score 95, $930',['T5','Aug']],
 ['Vale','organic, 86 kg, score 89, $910',['P3','Jul']]],'Arbor',['Lot','Dispatch month']),
trail(4,'Forum Language Desk','会议口译接力',
 'booth','outgoing language',[
 ['Q7','Input Italian. Relay to English.','English',['K1','D4'],['Italian','English','Korean']],
 ['K1','Input English. Relay to Greek.','Greek',['M6'],['Greek','English','French']],
 ['D4','Input English. Relay to Hindi.','Hindi',['P9'],['Arabic','English','Hindi']],
 ['M6','Input Greek. Relay to French.','French',['R2'],['Greek','French','Spanish']],
 ['P9','Input Hindi. Relay to Tamil.','Tamil',[],['Tamil','Hindi','Bengali']],
 ['R2','Input French. Relay to Dutch.','Dutch',[],['Spanish','French','Dutch']]]),
trail(5,'Harbor College Exchange','跨院系换课学分核对',
 'module','accepted credits (use 0 when waived, otherwise use the transfer value, not the original)',[
 ['CS1','Original 4, transfer 3, active.','3',['ML2'],['4','3','0']],
 ['ML2','Original 6, transfer 4, waived.','0',['DV3','IS7'],['4','6','0']],
 ['DV3','Original 2, transfer 1, active.','1',['LA5'],['1','2','0']],
 ['IS7','Original 5, transfer 3, active.','3',['ET9'],['5','3','0']],
 ['LA5','Original 3, transfer 2, waived.','0',['BC4'],['0','2','3']],
 ['ET9','Original 3, transfer 4, active.','4',[],['3','0','4']],
 ['BC4','Original 5, transfer 2, active.','2',[],['5','2','0']]]),
join(6,'Metro Lost Property','失物认领核对',
 'Select the locker matching BOTH the item and color.',[
 ['LC5','W2','blue tote','18'],['LC8','W5','gray hat','31'],['LC9','W3','black case','47'],['LC2','W8','pink scarf','25']],
 [['W5','32 gray coat, 31 gray hat, 30 red hat',['30','31','32']],['W8','25 pink scarf, 22 pink cap, 28 gray scarf',['22','25','28']],
 ['W2','17 blue bag, 18 blue tote, 19 tan tote',['18','17','19']],['W3','43 black pack, 49 black tote, 47 black case',['43','49','47']]]),
join(7,'Mosaic Warranty Intake','设备保修核定',
 'Choose Covered if age does not exceed the warranty limit, otherwise Paid. Physical damage always needs Inspection.',[
 ['MP3','Luna','12 months old, no damage','Covered'],['MP7','Terra','9 months old, physical damage','Inspection'],
 ['MP1','Sol','15 months old, no damage','Paid'],['MP8','Aero','21 months old, no damage','Covered'],
 ['MP5','Nova','13 months old, no damage','Paid']],
 [['Terra',18],['Aero',24],['Luna',12],['Nova',12],['Sol',14]].map(([id,m])=>[id,'Warranty limit '+m+' months',['Covered','Inspection','Paid']])),
join(8,'Orchid Stage Rehearsals','排练场地调度',
 'Pick the first open slot at or after the call time. The schedule uses 24-hour time.',[
 ['Duet','East','call 10:00','10:30'],['Trio','West','call 13:00','13:00'],
 ['Choir','North','call 15:30','16:00'],['Band','South','call 11:30','12:30']],
 [['North','14:00 open, 15:30 busy, 16:00 open',['14:00','15:30','16:00']],['East','09:00 open, 10:30 open, 11:00 open',['09:00','10:30','11:00']],
 ['South','11:30 busy, 12:30 open, 14:30 open',['11:30','12:30','14:30']],['West','12:45 open, 13:00 open, 13:30 busy',['12:45','13:00','13:30']]]),
// A public rate revision invalidates the old comparison immediately after the first reservation.
// The revised sheet remains available, so a user can correct either choice before sealing.
(function(){
 const bids=[['Surge',9,74,74],['Beam',12,79,84],['Drift',24,76,95],['Oasis',18,80,80],['Fjord',6,69,75]];
 const goal='Inspect and shortlist every provider. Compare the shortlist. Reserve the lowest rate on a term of at least 12 months. A tariff revision will follow. Acknowledge it and reopen comparison, then select the new lowest eligible rate and review. Seal both selections in one report.';
 return task(9,'Daylight Energy Switch','电价合约变更','revised-tariffs',goal,22,
  'Five inspections, shortlists and returns cost 15 actions. Compare, reserve, acknowledge, reopen, choose, review and seal cost seven.',
  ()=>({saved:[],row:0,first:null,last:null}),s=>{
    const offer=(i,r)=>bids[i][0]+' / '+bids[i][1]+' months / '+bids[i][r?3:2]+' cents';
    const saved=s.saved.map(i=>bids[i][0]).join(', ')||'empty';
    const record='Initial: '+(s.first||'none')+' / Revised: '+(s.last||'none');
    switch(s.page){
      case 'index':return ['Provider directory','Shortlist: '+saved,[
        ...bids.map(([k],i)=>['Inspect '+k,t=>{t.row=i;t.page='provider'},!s.saved.includes(i)]),go('Compare shortlist','initial',s.saved.length===bids.length)]];
      case 'provider':return ['Provider details',offer(s.row,false)+'\nShortlist: '+saved,[
        ['Add to shortlist',t=>{if(!t.saved.includes(t.row))t.saved.push(t.row)},!s.saved.includes(s.row)],
        go('Return to providers','index',s.saved.includes(s.row))]];
      case 'initial':return ['Initial comparison',s.saved.map(i=>offer(i,false)).join('\n')||'Shortlist is empty.',[
        ...s.saved.map(i=>['Reserve '+bids[i][0],t=>{t.first=bids[i][0];t.last=null;t.page='notice'},i===2]),go('Return to providers','index')]];
      case 'notice':return ['Tariff revision','The rates have changed. Check the revised shortlist. '+record,[go('Acknowledge','alert',true),go('Cancel reservation','initial')]];
      case 'alert':return ['Contract workspace','Revision acknowledged. '+record,[go('Reopen comparison','updated',true),go('Edit initial reservation','initial')]];
      case 'updated':return ['Revised comparison',s.saved.map(i=>offer(i,true)).join('\n'),[
        ...s.saved.map(i=>['Select '+bids[i][0],t=>{t.last=bids[i][0];t.page='selection'},i===3]),go('Edit initial reservation','initial')]];
      case 'selection':return ['Tariff selection',record,[go('Review report','review',true),go('Change new selection','updated')]];
      case 'review':return ['Tariff report',record,[seal(record),go('Revise','updated')]];
   }
 },s=>[s.saved.length+Number(s.first==='Drift')+Number(s.last==='Oasis'),7]);
})(),
trail(10,'Town Library Circulation','图书分馆调拨',
 'branch','dispatch code (send when free copies exceed holds, hold when tied, request otherwise)',[
 ['Bay','Free 3, holds 2.','send',['Sun','Elm'],['request','send','hold']],
 ['Sun','Free 2, holds 2.','hold',['Bee','Ash'],['send','hold','request']],
 ['Elm','Free 1, holds 2.','request',['Oak'],['send','hold','request']],
 ['Bee','Free 3, holds 4.','request',[],['request','hold','send']],
 ['Ash','Free 3, holds 0.','send',['New'],['hold','send','request']],
 ['Oak','Free 0, holds 0.','hold',['Old'],['send','request','hold']],
 ['New','Free 1, holds 0.','send',[],['hold','send','request']],
 ['Old','Free 0, holds 1.','request',[],['send','request','hold']]])
];
