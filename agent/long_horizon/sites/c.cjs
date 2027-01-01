'use strict';
// Keep answer keys outside state, controls and screen text.
const suite=[];
const show=x=>x||'unset';
const rot=(a,n)=>a.length?a.map((_,i)=>a[(i+n)%a.length]):[];
function make(id,title,zh,family,goal,min,bound,init,display,change,score,answers){
  const view=s=>s.end?{page:'Receipt',text:'Local confirmation for '+title+'\n'+s.end,actions:[]}:display(s);
  const move=(s,i)=>{
    const a=view(s).actions[i];
    if(a===undefined)throw Error(id+' invalid action '+i);
    const t=structuredClone(s); change(t,a); return t;
  };
  const grade=s=>{
    const [good,total,missing]=score(s),done=Boolean(s.end),ok=done&&good===total;
    return {done,ok,progress:(good+Number(ok))/(total+1),reason:ok?'Completed':(done?'Incorrect configuration':'Pending')+(missing?' / '+missing:'')};
  };
  const oracle=s=>s.end?[]:answers(s).map(x=>view(s).actions.indexOf(x));
  suite.push({id,title,zh,family,goal,min,bound,init,view,move,grade,oracle});
}
function check(arr,expected,names,extra=[],total=extra.length){
  const miss=names.filter((_,i)=>arr[i]!==expected[i]);
  return [names.length-miss.length+extra.filter(Boolean).length,names.length+total,miss.join(', ')];
}
const parts=spec=>spec.split('|').map(r=>r.split('/'));
function steps(id,title,zh,goal,spec,publish,err){
  const rows=parts(spec),n=rows.length,names=rows.map(r=>r[0]),key=rows.map(r=>r[1]),at=[2,n-2];
  const init=()=>({v:Array(n).fill(''),i:0,err:0,resumed:0,end:''});
  const next=s=>s.i===n-1?'Review setup':'Next';
  const sum=s=>names.map((x,i)=>x+'='+show(s.v[i])).join(' · ');
  const view=s=>{
    if(s.err)return {page:'Sync interrupted',text:err[s.resumed]+'\nDraft preserved. Return to the previous field to edit.',actions:rot(['Retry sync','Back'],s.resumed+1)};
    if(s.i===n)return {page:'Review settings',text:sum(s),actions:rot([publish,'Back'],n)};
    const i=s.i;
    return {page:(i+1)+' of '+n+' / '+names[i],text:'Current '+names[i]+' = '+show(s.v[i])+'\nDraft · '+sum(s),actions:rot([...rows[i].slice(1),...(s.v[i]?[next(s)]:[]),...(i?['Back']:[])],i*3+Number(id.slice(1)))};
  };
  const change=(s,a)=>{
    if(a==='Back'){if(s.err)s.err=0;else s.i--;return}
    if(a==='Retry sync'){s.err=0;s.resumed++;s.i++;return}
    if(a===publish){s.end=a;return}
    if(a===next(s)){if(at[s.resumed]===s.i+1)s.err=1;else s.i++;return}
    s.v[s.i]=a;
  };
  const oracle=s=>[s.err?'Retry sync':s.i===n?publish:s.v[s.i]===key[s.i]?next(s):key[s.i]];
  make(id,title,zh,'Sequential setup',goal+' Retry failed syncs. Review and '+publish.toLowerCase()+'.',2*n+3,
    n+' fields each require a selection and advance. Two initial syncs fail once. One final confirmation.',init,view,change,s=>check(s.v,key,names,[s.resumed>=1,s.resumed===2]),oracle);
}
steps('c01','Castroom / episode 28','播客定时发布',
 'Prepare episode 28. Use the edited audio, mono sound, spoken category and general rating. Keep original artwork. Choose English, include transcripts, disable ads and schedule for Friday.',
 'Audio/Edited/Raw/Teaser|Sound/Mono/Stereo/Spatial|Category/Spoken/Music/Sports|Rating/General/Explicit/Unrated|Artwork/Original/Series/None|Language/English/Japanese/Italian|Transcript/Include/Omit/Auto|Ads/Disabled/Enabled/Partner|Schedule/Friday/Sunday/Now','Queue episode',
 ['Audio encoder timed out.','Transcript upload lost its connection.']);
steps('c02','Juniper billing / branch 37','分店电子账单',
 'Enroll branch 37 in electronic billing. Bill quarterly in EUR. Pick the shortest payment period of at least 25 days. Send PDF to Finance via email. Use an itemized view with tax shown, no paper copy, and notify once.',
 'Cycle/Quarterly/Monthly/Yearly|Currency/EUR/JPY/USD|Payment period/30 days/15 days/45 days|Document/PDF/CSV/XML|Recipient/Finance/Sales/Owner|Delivery/Email/Portal/Post|Detail/Itemized/Summary/Aggregate|Tax/Show/Hide/Exclude|Paper copy/None/One/Two|Reminders/Once/Never/Weekly','Enroll branch',
 ['Exchange service disconnected.','Ledger sync timed out.']);
steps('c03','Weekender / city briefing','本地简讯推送',
 'Prepare the weekend news digest. Send to local subscribers via push in the morning. Use a compact layout and quiet alerts. Keep tracking off. Use the smallest cap that serves all 630 readers. Use the weekend tag. Release to pilot only.',
 'Audience/Local/National/All|Channel/Push/Email/Feed|Time/Morning/Noon/Evening|Layout/Compact/Photo/Standard|Alerts/Quiet/Default/Loud|Tracking/Off/On/Sampled|Reader cap/650/600/800|Tag/Weekend/Daily/City|Rollout/Pilot/Public/Internal','Launch digest',
 ['Subscriber list connection dropped.','Reader counter timed out.']);

function panels(id,title,zh,goal,spec,slot,newValue,notice,save){
  const rows=parts(spec),names=rows.map(x=>x[0]),key=rows.map(x=>x[1]),n=names.length,alt=key.slice();alt[slot]=newValue;
  const init=()=>({v:Array(n).fill(''),i:-1,edit:'',state:'board',revision:false,end:''});
  const open=i=>'Edit '+names[i];
  const todo=s=>s.v.map((v,i)=>[v,i]).filter(([v])=>!v).map(([,i])=>open(i));
  const view=s=>{
    const sum=s.v.map((v,i)=>names[i]+' = '+show(v)).join('\n');
    const notes=s.revision?'\nRevision · '+notice:'';
    if(s.state==='review')return {page:'Review changes',text:sum+notes,actions:[save,'Return to settings']};
    if(s.state==='conflict')return {page:'Policy change',text:notice+'\nAffected selection was cleared. Reopen settings and apply the new requirement.',actions:['Read old draft','Reopen settings']};
    if(s.state==='old')return {page:'Previous selection',text:'Expired · '+names[slot]+' = '+s.expired,actions:['Back to notice','Reopen settings']};
    if(s.state==='edit'){
      const i=s.i,opts=rows[i].slice(1);
      if(s.revision&&i===slot)opts[0]=newValue;
      return {page:'Edit '+names[i],text:'Selected = '+show(s.edit)+'\nApply saves this section. Cancel discards changes.'+notes,actions:rot([...opts,'Cancel',...(s.edit?['Apply']:[])],i*2+1)};
    }
    return {page:'Settings console',text:sum+notes,actions:rot([...names.map((_,i)=>open(i)),...(!todo(s).length?['Review changes']:[])],Number(id.slice(1)))};
  };
  const change=(s,a)=>{
    if(a===save)s.end=a;
    else if(a==='Review changes'){
      if(!s.revision){s.expired=s.v[slot];s.v[slot]='';s.revision=true;s.state='conflict'}else s.state='review';
    }else if(a==='Read old draft')s.state='old';
    else if(a==='Back to notice')s.state='conflict';
    else if(['Cancel','Return to settings','Reopen settings','Apply'].includes(a)){
      if(a==='Apply')s.v[s.i]=s.edit;s.edit='';s.i=-1;s.state='board';
    }else if(s.state==='edit')s.edit=a;
    else{s.i=names.findIndex((_,i)=>open(i)===a);s.edit=s.v[s.i];s.state='edit'}
  };
  const oracle=s=>{
    if(s.state==='review')return [save];
    if(s.state==='conflict'||s.state==='old')return ['Reopen settings'];
    const desired=s.revision?alt:key;
    if(s.state==='edit')return [s.edit===desired[s.i]?'Apply':desired[s.i]];
    const edits=desired.flatMap((v,i)=>v!==s.v[i]?[open(i)]:[]);
    return edits.length?edits:['Review changes'];
  };
  make(id,title,zh,'Revised workspace',goal+' On a policy change follow the new requirement. Review changes and '+save.toLowerCase()+'.',3*n+7,
    n+' initial sections and one invalidated section each need open, choice, apply. Two reviews, one reopen and one confirmation.',
    init,view,change,s=>check(s.v,s.revision?alt:key,names,[s.revision]),oracle);
}
panels('c04','Morrow / studio seats','团队订阅变更',
 'Set Studio plan and annual term. Use the smallest seat pack covering 14 staff. Select shared storage, standard support and manual renewal.',
 'Plan/Studio/Basic/Pro|Term/Annual/Monthly/Quarterly|Seats/15 seats/10 seats/20 seats|Storage/Shared/Personal/External|Support/Standard/Express/Chat|Renewal/Manual/Automatic/Suspended',2,'18 seats','15 pack retired. Use the smallest remaining pack for 14 staff.','Activate plan');
panels('c05','Oak Street / shop opening','新店营业设置',
 'Prepare a new bakery. Open at 07, close at 18. Use pickup only and take cards. Set orders to the maximum cap under 100. Choose the east counter.',
 'Opening/07/08/09|Closing/18/19/20|Delivery/Pickup/Courier/Both|Payments/Cards/Cash/Voucher|Daily cap/90/120/50|Counter/East/West/South',5,'North','East counter closed. Switch to North. Avoid West and South.','Open shop');
panels('c06','Orbit / new editor','入职工作区配置',
 'Provision an editor in Design. Grant project access only, use the blue workspace and a laptop. Require a passkey.',
 'Role/Editor/Viewer/Admin|Group/Design/Research/Sales|Scope/Project/Team/Company|Workspace/Blue/Red/Green|Device/Laptop/Desktop/Tablet|Authentication/Passkey/Authenticator/SMS',4,'Thin client','Laptops exhausted. Use a thin client except for Admin.','Provision account');

function calendar(id,title,zh,goal,spec,disrupt,notice,submit){
  const rows=parts(spec),n=rows.length,names=rows.map(r=>r[0]),key=rows.map(r=>r[1]);
  const link=i=>'Schedule '+names[i];
  const init=()=>({v:Array(n).fill(''),edit:'',i:-1,notice:false,offline:false,end:'',stage:'calendar'});
  const view=s=>{
    const sum=s.v.map((v,i)=>names[i]+' → '+show(v)).join('\n');
    if(s.stage==='offline')return {page:'Calendar offline',text:'Server busy. Your current selection is preserved. Retry to keep it or discard to start over.',actions:['Discard','Retry booking']};
    if(s.stage==='summary')return {page:'Review calendar',text:sum,actions:['Return to calendar',submit]};
    if(s.stage==='changed')return {page:'Availability change',text:notice+'\nPending appointment needs another slot.',actions:['Return to calendar','Pick another slot']};
    if(s.stage==='calendar')return {page:'Schedule board',text:sum+(s.notice?'\n'+notice:''),actions:rot([...names.map((_,i)=>link(i)),...(!s.v.includes('')?['Review calendar']:[])],n-2)};
    if(s.stage==='confirm')return {page:'Hold time for '+names[s.i],text:'Selected '+s.edit+' for '+names[s.i]+'. Confirm this reservation or choose again.',actions:rot(['Confirm time','Change time','Discard'],s.i+1)};
    const opts=rows[s.i].slice(1);
    if(s.i===disrupt){
      if(!s.notice)opts[0]='10:30';
      else opts.push('14:20');
    }
    return {page:'Select time for '+names[s.i],text:'Current reservation = '+show(s.v[s.i])+'\nAvailable local times for '+names[s.i]+(s.notice?'\n'+notice:''),actions:rot([...opts,'Return to calendar'],s.i+2)};
  };
  const change=(s,a)=>{
    const back=()=>{s.stage='calendar';s.i=-1;s.edit=''};
    if(a===submit)s.end=a;
    else if(a==='Review calendar')s.stage='summary';
    else if(a==='Discard'||a==='Return to calendar')back();
    else if(a==='Pick another slot'||a==='Change time')s.stage='select';
    else if(a==='Confirm time'||a==='Retry booking'){
      if(s.i===0&&!s.offline){s.offline=true;s.stage='offline'}
      else{s.v[s.i]=s.edit;back()}
    }else if(s.stage==='calendar'){
      s.i=names.findIndex((_,i)=>a===link(i));s.stage='select';
    }else if(s.i===disrupt&&!s.notice){s.stage='changed';s.notice=true}
    else{s.edit=a;s.stage='confirm'}
  };
  const oracle=s=>{
    const todo=key.flatMap((v,i)=>s.v[i]===v?[]:[link(i)]);
    if(s.stage==='calendar')return todo.length?todo:['Review calendar'];
    if(s.stage==='summary')return [submit];
    if(s.stage==='changed')return ['Pick another slot'];
    if(s.stage==='confirm')return [s.edit===key[s.i]?'Confirm time':'Change time'];
    if(s.stage==='offline')return ['Retry booking'];
    return [s.i===disrupt&&!s.notice?'10:30':key[s.i]];
  };
  make(id,title,zh,'Appointment board',goal+' If availability changes follow the notice. Retry interruptions. Review and '+submit.toLowerCase()+'.',n*3+5,
    n+' appointments need open, select and confirm. One forced selection refresh needs two extra steps, one reservation sync fails once, then review and confirm.',
    init,view,change,s=>check(s.v,key,names,[s.notice,s.offline]),oracle);
}
calendar('c07','Canal museum / tours','博物馆导览调度',
 'Reserve a separate tour for each team. Pick the earliest available time at or after 09:00 for each team.',
 'Birch/09:05/08:15/09:30|Flint/09:15/08:45/10:15|Lake/11:10/08:15/12:40|Pearl/09:10/09:25/10:00|Reed/09:40/08:30/11:00',2,'Lake hours changed. Keep the earliest available time at or after 09:00.','Publish tours');
calendar('c08','Pier gym / training timetable','健身课程排期',
 'Place each class in the latest available slot finishing no later than 13:00. Each class runs exactly one hour.',
 'Spin/11:30/12:05/10:00|Yoga/12:00/10:00/12:30|Boxing/11:00/10:00/12:20|Pilates/11:45/10:00/12:40|Rowing/10:50/10:00/13:00|Dance/11:55/11:30/12:10',4,'Rowing room updated. Keep the latest start at or before noon.','Post timetable');

function switches(id,title,zh,goal,spec,send){
  const rows=parts(spec),n=rows.length,names=rows.map(r=>r[0]),key=rows.map(r=>r.slice(1,3).sort().join(' + '));
  const init=()=>({v:Array(n).fill(''),i:-1,edit:[],state:'index',faults:0,end:''});
  const link=i=>'Manage '+names[i];
  const view=s=>{
    if(s.state==='fault')return {page:'Device connection',text:(s.faults===1?'Gateway offline.':'Connection dropped again.')+' Draft preserved on retry.',actions:rot(['Retry connection','Discard draft'],s.faults)};
    if(s.state==='switches'){
      const i=s.i,labels=rot(rows[i].slice(1),i*3+Number(id.slice(1)));
      return {page:names[i]+' / settings',text:'Select exactly two. Other features must stay off.\nEnabled = '+(s.edit.join(' + ')||'none')+'\nA new draft starts with all toggles off.',actions:rot([...labels.map(x=>(s.edit.includes(x)?'Disable ':'Enable ')+x),'Cancel',...(s.edit.length===2?['Apply pair']:[])],i+1)};
    }
    const sum=s.v.map((v,i)=>names[i]+' = '+show(v)).join('\n');
    if(s.state==='summary')return {page:'Review profile',text:sum,actions:[send,'Back to groups']};
    return {page:'Feature groups',text:sum,actions:[...rot(names.map((_,i)=>link(i)),2),...(!s.v.includes('')?['Review profile']:[])]};
  };
  const change=(s,a)=>{
    const back=()=>{s.state='index';s.edit=[];s.i=-1};
    if(a===send)s.end=a;
    else if(a==='Review profile')s.state='summary';
    else if(['Back to groups','Discard draft','Cancel'].includes(a))back();
    else if(a==='Apply pair'||a==='Retry connection'){
      if(s.i===2&&s.faults<2){s.state='fault';s.faults++}
      else{s.v[s.i]=s.edit.sort().join(' + ');back()}
    }else if(s.state==='index'){s.i=names.findIndex((_,i)=>link(i)===a);s.state='switches'}
    else if(a.startsWith('Enable '))s.edit.push(a.slice(7));
    else s.edit=s.edit.filter(x=>x!==a.slice(8));
  };
  const oracle=s=>{
    if(s.state==='summary')return [send];
    if(s.state==='fault')return ['Retry connection'];
    if(s.state==='index'){
      const todo=key.flatMap((v,i)=>s.v[i]===v?[]:[link(i)]);
      return todo.length?todo:['Review profile'];
    }
    const pair=key[s.i].split(' + '),off=s.edit.filter(x=>!pair.includes(x)),on=pair.filter(x=>!s.edit.includes(x));
    return off.length?off.map(x=>'Disable '+x):on.length?on.map(x=>'Enable '+x):['Apply pair'];
  };
  make(id,title,zh,'Feature pairs',goal+' Retry connection issues. Review profile and '+send.toLowerCase()+'.',4*n+4,
    n+' groups require open, enable twice, and apply. Two consecutive connection failures require two retries. Review and confirm.',
    init,view,change,s=>check(s.v,key,names,[s.faults>=1,s.faults===2]),oracle);
}
switches('c09','Volt / charging station','共享充电站配置',
 'Set the public station profile. Enable badge and app access, card and wallet payments, SMS and email notices, English and French display, and camera and light for safety.',
 'Access/Badge/App/Guest/Staff|Payment/Card/Wallet/Cash/Coupon|Notices/SMS/Email/Phone/Push|Display/English/French/Italian/Spanish|Safety/Camera/Light/Beacon/Alarm','Activate profile');
switches('c10','Lantern / charity race','公益赛事功能配置',
 'Configure the race app. In each group activate both available choices except the ones listed here. Entry excludes Guest and Press. Course excludes Map and Forecast. Results excludes Photos and Video. Volunteer excludes Meals and Lodging.',
 'Entry/Runner/Coach/Guest/Press|Course/Markers/Water/Map/Forecast|Results/Time/Rank/Photos/Video|Volunteer/Badge/Shift/Meals/Lodging','Release app');
module.exports=suite;
