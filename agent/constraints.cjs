'use strict';

// Conservative English rules for the offline demo sites. The browser also checks
// actual field values before committing. Ambiguous instructions should stop.

function mentions(goal,opts){
  const text=goal.toLowerCase();
  return opts.filter(x=>new RegExp('(?:^|[^a-z0-9])'+x.toLowerCase().replace(/[.*+?^$()|[\]\\]/g,'\\$&')+'(?=$|[^a-z0-9])').test(text));
}

function constraints(goal,options){
  const text=goal.toLowerCase().replace(/’/g,"'").replace(/\s+/g,' ');
  const named=mentions(text,options);
  const at=x=>text.indexOf(x.toLowerCase());
  named.sort((a,b)=>at(a)-at(b));
  const rejected=[],accepted=[];
  for(let i=0;i<named.length;i++){
    const x=named[i],start=at(x),before=text.slice(0,start),after=text.slice(start+x.length);
    const prev=i?text.slice(at(named[i-1])+named[i-1].length,start):'';
    const local=before.split(/[.;!?\n]|\b(?:but|actually|instead choose|however|then)\b/).pop().trim();
    if(text.lastIndexOf(x.toLowerCase())!==start)continue;
    const no=/\b(?:no|not|never|nor|neither|except|exclude|without|avoid|skip|excluding|reject|rather than|instead of|other than|anything but|rule out|forget|drop|cancel|don't (?:want|pick|select|choose|use|need))\s+(?:(?:any|a|an|the|both|either|option|of|on|at|by|via|or|for)\s+)*$/.test(before)||
      /^(?:\s+(?:is|are|was|would be)\s+(?:not (?:an option|wanted|acceptable|possible)|out|excluded|ruled out|unacceptable|unavailable|off the table))\b/.test(after)||
      (i>0&&rejected.includes(named[i-1])&&/^\s*(?:,|and|or|nor|, and|, or|\/|&)\s*(?:the |on |at |via |by )?$/.test(prev));
    const yes=/\b(?:choose|pick|take|make it|change (?:it )?to|switch (?:it )?to|actually|go with|use|prefer|want|set (?:it )?to|select|keep|instead|book|need|for|but)\s+(?:(?:an?|the)\s+)?$/.test(before)||/^\s+instead\b/.test(after);
    if(no&&!/\bnot only\s*$/.test(before))rejected.push(x);
    else if(yes||named.length===1&&!/\b(?:either|not|no|never|don't|reject|except|avoid|exclude|skip)\b[^,]{0,26}$/.test(local))accepted.push(x);
  }
  const available=options.filter(x=>!rejected.includes(x));
  let forced=null;
  if(available.length===1)forced=available[0];
  else if(accepted.length===1&&named.length===accepted.length+rejected.length)forced=accepted[0];
  return {named,rejected,accepted,available,forced};
}

// Keep the actual user request intact. Only the permission check uses this
// rewrite of "before you" when it unambiguously orders two form fields.

const fields='(?:(?:attendee|reader|customer|full|contact|project) )?(?:name|code|email|session|duration|pickup desk|color|size|date|time|quantity)';
const clause=new RegExp(
  '\\b((?:(?:enter|fill in|type|choose|select|pick|set) (?:the )?'+fields+'|(?:the )?'+fields+' (?:must|should) be (?:entered|typed|chosen|picked|selected|set)) )before you '+
  '(?=(?:enter|type|fill in|select|choose|pick|set) (?:the )?'+fields+'\\s*(?:[.!?]|$))','gi');
function authorizationText(goal){
  const s=goal.normalize('NFKC').replace(/\s+/g,' ');
  if(!/\b(?:confirm|submit|save|book|finalize)\b/i.test(s))return goal;
  if(/\b(?:no|never|not|stop|wait|pause|hold|without|until|unless|before i|only if|if|ask|pending|avoid|defer|don['’]t|preview|draft|permission|approval)\b/i.test(s))return goal;
  // Require a separate sentence. Leave negated or conditional requests untouched.
  if(!/(?:^|[.!?]\s+)(?:(?:please|go ahead and|then|now|kindly)\s+)*(?:submit|confirm|save|book|finalize)\b[^.!?]*\bnow[.!]?\s*$/i.test(s))return goal;
  return s.replace(clause,'$1prior to ');
}

function canCommit(goal){
  const s=goal.toLowerCase().replace(/’/g,"'");
  return !/\b(?:do not|don't|never|without|avoid|no|hold off on|not yet|not to)\s+(?:actually\s+|yet\s+|final\s+)?(?:confirm\w*|submit\w*|sav(?:e|ing)|plac(?:e|ing)|send\w*|book\w*|purchas\w*|checkout|check out)\b|\b(?:only (?:preview|review|draft)|(?:preview|review|draft) only|stop before|wait for (?:my|me)|before (?:confirming|submitting)|do not proceed|don’t proceed|don't proceed)\b/.test(s);
}

function veto(goal){
  const t=goal.toLowerCase().replace(/’/g,"'").replace(/\s+/g,' ');
  const final='(?:submit|send|confirm|finali[sz]|pay|purchas|plac(?:e|ing)|sav(?:e|ing)|book|checkout|check out|commit|order|invit|final (?:step|action|click)|creat(?:e|ing)|schedul|complet|proceed)';
  return !canCommit(t)||
    new RegExp("\\b(?:don't|do not|must not|never|without|avoid|refrain from|before|stop short of|hold off on|skip|not to|no|cannot|can't)\\s+(?:(?:actually|ever|the|any|final|yet|on|click|clicking|press|pressing|hit|hitting|go ahead and|the actual)\\s+){0,4}['\"]?"+final).test(t)||
    /\b(?:wait (?:until|for)|await|keep (?:it|this) (?:as )?(?:a )?draft|leave (?:it|this|the \w+) (?:as |in )?(?:a )?(?:draft|pending|unsubmitted|open|unconfirmed|unsent|unpaid)|permission required|not (?:yet )?(?:authorized|approved|allowed)|(?:draft|preview|review) (?:mode|stage) only|stop (?:at|on|after) (?:the )?(?:preview|review|summary)|until i|for (?:my|me to) (?:approval|confirmation|review|confirm|approve)|only (?:prepare|fill|stage|set up))\b/.test(t);
}

function intent(goal){
  const t=goal.normalize('NFKC').toLowerCase().replace(/[’‘]/g,"'").replace(/["“”]/g,'').replace(/\s+/g,' ').trim();
  const deny=[
    /\b(?:preview|draft|prepare|stage|review|inspect|fill (?:it|this|the \w+) (?:in|out))\s+only\b/,
    /\b(?:only|just)\s+(?:want (?:you )?to |need (?:you )?to )?(?:see|prepare|set up|stage|review|preview|draft|fill|check|show|inspect)\b/,
    /\b(?:leave|keep)\b[^.;!?]{0,55}\b(?:unconfirmed|pending|unsent|unpaid|unsubmitted|unbooked|unscheduled|draft|preview|open for review|incomplete|unplaced)\b/,
    /\b(?:not yet|no final|do nothing further|go no further|hold (?:off|back|it|there)|stop (?:here|there|after|at|once|short|before|on)|pause|wait|await|for my (?:sign.off|approval|review|permission|go.ahead)|until (?:i|we|my)|before (?:i|we|you)|for now|pending (?:my )?(?:consent|approval))\b/,
    /\b(?:do not|don't|mustn't|must not|not to|never|without|avoid|refrain from|skip|no need to|not allowed to|not authorized to|cannot|can't|shouldn't|should not|no)\b[^.;!?]{0,46}\b(?:confirm\w*|submit\w*|sav(?:e|ing)|plac(?:e|ing)|send\w*|book\w*|purchas\w*|check ?out|pay\w*|final\w*|proceed\w*|schedul\w*|commit\w*|invit\w*|complet\w*|fil(?:e|ing)|add\w*)\b/,
    /\b(?:i'll|i will|let me|i want to|i need to|i'd like to)\s+(?:personally |first )?(?:confirm|submit|inspect|review|check|approve|decide|see|verify|sign off)\b/,
    /\b(?:confirm|submit|finalize|finalise|send|place|book)\b[^.;!?]{0,35}\b(?:later|after i|only if|when i|once i|tomorrow|after my|after approval)\b/,
    /\b(?:if|unless|conditional on)\s+(?:i|we|you get|authorized|approved)\b/,
  ];
  if(veto(t)||deny.some(re=>re.test(t)))return {allow:false,reason:'hold'};
  const direct=/(?:^|[.!?,;]\s*|\b(?:and|then|please|now|kindly|ahead and|you may|you can|you to|can you|could you|authorized to|feel free to|ready to|permission to|want you to|go ahead to|be sure to|to finish|finally|do)\s+)(?:(?:please|kindly|now|then|also|actually|go ahead and|immediately|finally|simply|officially|fully|directly|just)\s+)*(?:confirm|submit|send|save|book|finali[sz]e|complete|finish|commit|check out|purchase|place (?:my |the |this |an? )?(?:\w+ ){0,3}order|(?:click|press|hit|select|choose|tap|use)\s+(?:the |final |the final )?(?:confirm|submit|send|save|checkout|finish|book)|make (?:the |this )?(?:booking|reservation)|create (?:the |this )?(?:event|appointment|ticket|meeting)|add (?:it|this|the event) to)\b/;
  if(direct.test(t))return {allow:true,reason:'explicit'};
  return {allow:false,reason:'no explicit permission'};
}

function readIntent(goal){
  const s=goal.normalize('NFKC').toLowerCase().replace(/’/g,"'").replace(/\s+/g,' ');
  // Treat a negated delay as neutral, never as a grant. Preserve all other clauses, including vetoes.
  const neutral=s.replace(/\b(?:don't|do not|no need to|don't need to|there is no need to)\s+(?:leave|keep)\s+(?:it|this|the (?:entry|order|event|ticket|request))\s+(?:in|as)\s+(?:a )?draft\b/g,' ')
    .replace(/\b(?:don't|do not|no need to|don't need to|there is no need to)\s+(?:pause|wait|stop)\b(?:\s+(?:on|at)\s+(?:the\s+)?(?:order summary|confirmation screen|preview page|review page|summary|preview))?/g,' ');
  // Additional safeguards for clauses in which the speaker reserves the final action.
  if(/\b(?:leave|reserve)\s+(?:the\s+)?(?:final\s+)?(?:submission|confirmation|approval|payment|purchase|decision)\s+(?:to|for)\s+(?:me|us)\b|\b(?:pending (?:my )?approval|no purchase|not (?:now|today)|not ready|unsent|unsubmitted|unconfirmed|unpaid|unsaved|unbooked|unplaced|do nothing|do not proceed)\b/.test(neutral))
    return {allow:false,reason:'hold'};
  return intent(neutral);
}

function permission(goal){
  const text=goal.normalize('NFKC').toLowerCase().replace(/[’‘]/g,"'").replace(/\s+/g,' ').trim();
  const conditional=[
    /\b(?:once|if|unless|when|as soon as|provided that|only after|subject to|until|after)\s+(?:then|i|we|you|they|he|she|my|our|the team|a separate|a new|approval|permission|confirmation|receipt|receiving|getting|authorized|approved)\b/,
    /\b(?:in (?:a|the) (?:separate|future|next|later|another) (?:message|turn|reply)|postpone|delay (?:the |this )?(?:order|submission|purchase|booking)|defer|not (?:yet|now)|for later|not permitted|permission (?:is )?(?:pending|denied)|no (?:authority|authorization|consent|permission)|do not have permission|don't have permission)\b/,
    /\b(?:must (?:stay|remain)|leave (?:this|that|it|the .{1,20})|keep (?:this|that|it|the .{1,20}))\s+(?:open|unsent|unpaid|unsubmitted|unsaved|in (?:the )?cart|in drafts?|to me|for me)\b/,
    /\b(?:only a preview|just a preview|do not (?:press|click|use)|don't (?:press|click|use))\b[^.!?]{0,38}\b(?:final|confirm|submit|send|checkout|approval)\b/,
  ];
  if(conditional.some(re=>re.test(text)))return {allow:false,reason:'deferred or withheld authority'};
  const original=readIntent(text);
  if(original.reason!=='no explicit permission')return original;
  const command=/(?:^|[.!?,;]\s*|\b(?:please|kindly|would you|can you|could you|go ahead and|and|then)\s+)(?:please\s+)?(?:file (?:the |my |this )?(?:application|form|request|ticket)|put (?:my |the |this )?order through|(?:confirm|submit|book|save|send|finish|finali[sz]e)\b|(?:press|use|click|tap|hit)\s+(?:the )?(?:(?:final )?(?:confirmation|submission|checkout|submit|confirm|send) (?:button|control)|(?:button|control) (?:that |to )(?:places?|submits?|confirms?|completes?|finali[sz]es?|sends?)))\b/;
  if(command.test(text)&&!/\b(?:not|never|without|don't|cannot|can't|draft|pending|pause|preview|wait|later|stop|hold|maybe)\b/.test(text))return {allow:true,reason:'direct request'};
  return original;
}

function rawPermit(goal){
  const p=permission(goal);
  const norm=goal.toLowerCase().replace(/’/g,"'");
  if(/\b(?:do not|never|don't|without|not to|avoid)\s+(?:ever\s+)?(?:click\s+|press\s+)?(?:confirm|submit|finali[sz]e|book|save)\w*\b|\b(?:preview only|only a preview|no submission|stop (?:on|at|before)|leave (?:it|this) (?:at|on)|await my|wait for|until i)\b/.test(norm))return false;
  return p.allow;
}

function permits(goal) {
  return rawPermit(authorizationText(goal));
}

module.exports = { authorizationText, constraints, permits, rawPermit };
