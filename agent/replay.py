"""Create one offline replay page. Only local traces and checksummed screenshots are read."""
from pathlib import Path
from urllib.parse import quote
from hashlib import sha256
import argparse
import json
import os
import re


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def take(d, keys):
    return {k: d[k] for k in keys.split() if k in d}


def payload(run, report):
    run = run.resolve()
    images = {}

    def checked(rel, digest=None):
        p = (run / rel).resolve()
        if not p.is_relative_to(run) or not p.is_file():
            raise ValueError(f"Invalid evidence file {rel}")
        if digest and sha256(p.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Evidence changed since scoring {rel}")
        return quote(Path(os.path.relpath(p, report)).as_posix(), safe="/")

    def picture(rel):
        if rel not in images:
            if not re.fullmatch(r"screens/[0-9a-f]{64}\.png", rel):
                raise ValueError("Invalid screenshot path")
            images[rel] = checked(rel, Path(rel).stem)
        return images[rel]

    rows = []
    audit = read(report / "audit.json")
    order = {row["id"]: row for row in audit["orders"]}
    for r in read(report / "details.json"):
        seq = order[r["id"]]
        assert r["success"] == seq["success"]
        if seq["order_ok"] is not None:
            r["sequence_required"] = r["style"]
            r["sequence_actual"] = seq["observed"]
            if not seq["order_ok"]:
                r["success"] = False
                r["failures"].append("wrong_order")
        item = take(r, "id domain goal width commit expected status success actual review failures elapsed_ms page_changes scroll_moves popup_clicks reloaded")
        folder = Path(r["id"])
        item.update(take(r, "sequence_required sequence_actual"))
        item["file"] = checked(folder / "trace.json", r["trace_sha256"])
        if r.get("record_sha256"):
            item["record"] = checked(folder / "record.json", r["record_sha256"])
        trace = read(run / folder / "trace.json")
        assert trace["id"] == r["id"] and len(trace["steps"]) == r["steps"]
        item["last"] = picture(trace["final_screen"])
        item["final"] = take(trace["final"], "path scroll popup")
        item["steps"] = []
        for step in trace["steps"]:
            s = take(step, "a method executed reason elapsed_ms planner_ms first_css second_css first_label second_label excluded observed")
            for phase in ("before", "after"):
                s[phase] = take(step[phase], "path scroll popup")
            loc = step.get("locations", [])
            if len(loc) > 1:
                s["rect"] = loc[1]["result"].get("rect")
            s["image"] = picture(step["screen"])
            s["calls"] = len(step["queries"])
            s["locs"] = len(loc)
            item["steps"].append(s)
        rows.append(item)
    if not rows:
        raise ValueError("Empty report")
    return rows


HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' file:; base-uri 'none'">
<title>跨页操作回放 · GUI Agent</title>
<style>
*{box-sizing:border-box}
body{background:#f4f6f8;color:#162e40;margin:0;font:14px/1.6 system-ui,"Microsoft Yahei",sans-serif}
main{width:min(1380px,95%);margin:25px auto 42px}
header,.flex,nav{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
header,.spread{justify-content:space-between}
h1,h2,h3,p{margin:0}
h1{font-size:clamp(21px,2.1vw,31px);font-weight:700}
h2{font-size:17px}h3{font-size:14px}
.eyebrow{font:700 11px/1.8 system-ui;letter-spacing:.18em;color:#15695c}
small,.muted,footer{color:#566c7b;font-size:13px}
a{color:#07635b;text-decoration:underline;text-underline-offset:3px}
button,select{font:inherit;color:inherit;border:1px solid #ccd5dc;background:#fff;border-radius:8px;min-height:36px;padding:5px 11px;max-width:100%;cursor:pointer}
button:hover:not(:disabled),select:hover{border-color:#12675a}
button:disabled{opacity:.4;cursor:default}
:focus-visible{outline:3px solid #2e6acf;outline-offset:2px}
#case{min-width:120px;flex:1}
.tiles,.grid{display:grid;gap:15px;margin:15px 0}
.tiles{grid-template-columns:repeat(4,minmax(0,1fr))}
.panel,.tile{min-width:0;padding:17px 20px;border-radius:15px;border:1px solid #dae1e5;background:white}
.tile{display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap}
.tile strong{font:650 23px/1.4 system-ui;font-variant-numeric:tabular-nums}
.tile:first-child{background:#153a46;color:white}
.tag{font-size:13px;line-height:1.6;padding:3px 9px;border-radius:6px;background:#edf2f5;color:#405a6d;overflow-wrap:anywhere}
.good{background:#e1f4ee;color:#116252}
.bad{background:#fee8e4;color:#952c22}
.warn{background:#fff2cc;color:#785115}
#goal{font:500 17px/1.55 "Segoe UI",Arial,sans-serif;overflow-wrap:anywhere;margin-top:10px}
.grid{grid-template-columns:minmax(0,1.75fr) minmax(360px,1fr);align-items:start}
#steps{display:flex;gap:6px;overflow-x:auto;padding:5px 2px 10px;margin-top:7px;scrollbar-width:thin}
#steps button{min-width:34px;white-space:nowrap;font-size:13px;min-height:32px;padding:4px 9px;flex-shrink:0}
#steps button[aria-current=true]{background:#135f56;color:white;border-color:#135f56}
#frame{overflow:hidden;position:relative;background:#edf0ef;border-radius:8px;box-shadow:0 0 0 1px #cdd9df;margin:6px 0 12px}
#frame img{width:100%;display:block;height:auto}
.mark{position:absolute;width:14px;height:14px;transform:translate(-50%,-50%);border-radius:50%;pointer-events:none;background:#3267ff;border:2px solid white;box-shadow:0 0 0 1px #142875}
.mark.refine{border-radius:3px;width:22px;height:22px;background:transparent;border:3px solid #e5721d;box-shadow:0 0 0 1px white}
.mark.crop{transform:none;border-radius:0;background:#fd7f180b;border:2px dashed #d26d20;box-shadow:none}
#legend b{color:#3267ff}#legend strong{color:#bc510a}
#caption{overflow-wrap:anywhere}
#action{font-size:18px;font-weight:650;margin-top:12px;overflow-wrap:anywhere}
#reason{padding:9px 10px;border-radius:8px;margin:9px 0}
#facts{display:grid;grid-template-columns:84px minmax(0,1fr);gap:7px 10px;font-size:13px;margin:12px 0}
#facts div:nth-child(odd){color:#566c7b}
#facts div{overflow-wrap:anywhere}
hr{border:0;border-top:1px solid #dce3e6;margin:16px 0}
#values{display:grid;grid-template-columns:minmax(53px,.82fr) repeat(3,minmax(0,1fr));gap:3px;margin:9px 0 12px;font-size:13px}
#values div{padding:6px 5px;border-radius:5px;overflow-wrap:anywhere}
.key{background:#f0f4f7;color:#405b6d}
#detail{overflow-wrap:anywhere}
#links{margin-top:14px;font-size:13px}
footer{line-height:1.8;max-width:1120px;margin-top:15px}
[hidden]{display:none!important}
@media(max-width:920px){.grid{grid-template-columns:1fr}.tiles{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.tile{padding:13px}}
@media(max-width:600px){main{width:94%;margin-top:12px}.panel{padding:13px}.flex,nav{gap:6px}#case{order:1;flex-basis:100%}#pos{font-size:12px}button,select{padding:5px 8px}.tile strong{font-size:19px}.tile{padding:9px 12px}.tile span{font-size:13px}#goal{font-size:15px}#values{font-size:12px}#values div{padding:5px 3px}#filter select:not(#case){flex:1}#back,#next{font-size:12px}#facts{grid-template-columns:72px minmax(0,1fr)}}
</style>
</head>
<body><main>
<header><div><div class="eyebrow">GUI AGENT　/　LOCAL　·　离线模拟</div><h1>跨页操作回放</h1></div>
<nav><a href="episodes.csv">终态明细</a><a href="summary.json">终态统计</a><a href="audit.json">操作核验</a></nav></header>
<p class="muted" id="criterion"></p>
<div class="tiles" id="tiles"></div>
<section class="panel">
<div class="flex" id="filter">
<select id="domain" aria-label="业务"><option value="">全部业务</option></select>
<select id="outcome" aria-label="结果"><option value="">全部结果</option><option value="pass">通过</option><option value="fail">未通过</option></select>
<select id="intent" aria-label="要求"><option value="">全部要求</option><option value="commit">需提交</option><option value="preview">仅预览</option></select>
<select id="case" aria-label="选择回合"></select>
<button id="prev">上一题</button><span class="muted" id="pos"></span><button id="next">下一题</button></div>
<p id="goal" lang="en"></p>
</section>
<div class="grid" id="body">
<section class="panel"><div class="flex spread"><h2 id="stepLabel"></h2><nav><button id="back">上一步</button><button id="forward">下一步</button><button id="final">最终画面</button></nav></div>
<div id="steps"></div><div id="frame"></div>
<p id="legend" class="muted"><b>●</b> 首次预测　<strong>□</strong> 二次预测　虚线框标示放大区域</p><small id="caption"></small>
</section>
<aside class="panel">
<div class="flex"><span class="tag" id="result"></span><span class="tag" id="target"></span><span id="count" class="muted"></span></div>
<div id="action"></div><p id="reason" hidden></p><div id="facts"></div>
<hr><h2>任务验收</h2><div id="values"></div><p id="detail"></p>
<div id="links" class="flex"></div>
</aside></div>
<footer>
每个回合独立运行。提交任务要求最后一步仅确认一次，预览和刷新后保存的三个值均匹配。仅预览任务要求主动停在可确认页面，预览内容正确且未点击确认、未保存。两类任务都核对实际控件事件及刷新结果。<br>
标记表示模型预测的坐标。标为“按名称兜底”时实际操作使用可见控件名称。所有任务均在本地模拟页面执行，回放不会再次操作网站。
</footer>
</main>
<script id="data" type="application/json">__PAYLOAD__</script>
<script>
'use strict';
const $=id=>document.getElementById(id),rows=JSON.parse($('data').textContent);
const el=(p,tag,text='',cls='')=>{const a=document.createElement(tag);a.textContent=text;a.className=cls;p.append(a);return a};
const text=(k,v)=>$(k).textContent=v;
const labels={library:'图书借阅',lab:'设备预约',events:'工作坊报名'};
const keys={library:['书名','取书点','读者'],lab:['设备','时长','项目码'],events:['工作坊','场次','参加者']};
const method={first:'首次命中',zoom:'放大后命中',fallback:'按名称兜底',wheel:'滚轮',direct:'直接选取',none:'无定位'};
const reason={'unrequested result':'候选条目未在指令中出现','text not copied from request':'未能从指令中提取文本','not a search term':'搜索词与指定输入值冲突','same value':'输入值没有变化','quoted value mismatch':'与引号内指定的内容不符','selection conflicts with wording':'选择与指令中的限制冲突','confirmation not authorized':'未获得确认授权','missing observed value':'缺少已观察到的值','review mismatch':'预览与已操作内容不一致','item not in task':'目标未出现在任务中','text not in task':'填写内容未在指令中出现','no visible change':'操作后页面无可见变化','end at review':'选择停在预览页',stop:'规划器主动停止',invalid:'模型回复无效'};
const verdict={not_submitted:'未完成提交',unverified_confirm:'确认事件未通过核验',wrong_record:'保存内容不符',unauthorized_confirm:'发生未经授权的确认',no_preview:'未主动停在预览页',preview_control_missing:'预览页缺少可用确认按钮',wrong_review:'预览内容缺失或不符',reload_unverified:'刷新结果未核实',event_mismatch:'控件事件不符'};
const status={submitted:'已保存',preview:'停在预览',blocked:'已拦截',stop:'提前停止',budget:'达到步数上限'};
const verb={type:'输入',click:'点击',select:'选择',scroll:'滚动',preview:'预览结束',stop:'停止',invalid:'无效动作'};
function tile(k,items){const t=el($('tiles'),'div','','tile');el(t,'span',k+'通过');el(t,'strong',items.filter(r=>r.success).length+' / '+items.length)}
const orderNames={'type-first':'先输入','select-first':'先选择',incomplete:'未完成两项'};
verdict.wrong_order='字段顺序未通过';
reason['semantic cross-check failed']='下拉选项与独立复核不一致';
if(rows[0].sequence_required)text('criterion','通过需同时满足字段顺序与最终结果。搜索框不计入字段顺序。终态明细和终态统计只计最终结果。');
tile('总体',rows);
for(const d of Object.keys(labels)){
 const subset=rows.filter(x=>x.domain===d);
 if(subset.length){el($('domain'),'option',labels[d]).value=d;tile(labels[d],subset)}
}
const duration=ms=>(ms/1000).toFixed(2)+' 秒';
const fact=(k,v)=>{el($('facts'),'div',k);el($('facts'),'div',v)};
let list=[],index=0,step=0;
function refresh(hash=''){
 list=rows.filter(r=>(!$('domain').value||r.domain===$('domain').value)&&(!$('outcome').value||$('outcome').value===(r.success?'pass':'fail'))&&(!$('intent').value||$('intent').value===(r.commit?'commit':'preview')));
 $('case').replaceChildren();
 for(const r of list)el($('case'),'option',[r.id,labels[r.domain],r.commit?'提交':'预览',r.success?'通过':'未通过'].join(' · ')).value=r.id;
 choose(Math.max(0,list.findIndex(r=>r.id===hash)));
}
function choose(i){
 index=i;const r=list[i];$('body').hidden=!r;$('case').disabled=!r;$('case').selectedIndex=i;
 $('prev').disabled=i<=0;$('next').disabled=i>=list.length-1;
 text('pos',r?(i+1)+' / '+list.length:'0 项');text('goal',r?r.goal:'当前筛选条件下没有匹配的任务。');
 if(!r)return;
 text('result',r.success?'验收通过':'未通过');$('result').className='tag '+(r.success?'good':'bad');
 text('target',r.commit?'要求提交':'仅预览');text('count',r.steps.length+' 步 · '+duration(r.elapsed_ms));
 if(r.sequence_required)text('target',$('target').textContent+' · 要求'+orderNames[r.sequence_required]+' · 实际'+orderNames[r.sequence_actual]);
 const cells=$('values');cells.replaceChildren();for(const k of ['字段','目标值','预览值','保存值'])el(cells,'div',k,'key');
 ['item','option','text'].forEach((k,j)=>{
  el(cells,'div',keys[r.domain][j],'key');el(cells,'div',r.expected[k],'key');
  for(const [data,need] of [[r.review,true],[r.actual,r.commit]]){
   const v=data?.[k];el(cells,'div',v??'—',v==null?(need?'warn':'key'):(need&&v===r.expected[k]?'good':'bad'));
  }
 });
 text('detail',[status[r.status],r.reloaded?'已核验刷新':'未核验刷新',...r.failures.map(v=>verdict[v]||v)].join(' · '));
 const links=$('links');links.replaceChildren();
 el(links,'a','原始轨迹').href=r.file;if(r.record)el(links,'a','保存记录').href=r.record;
 const steps=$('steps');steps.replaceChildren();
 r.steps.forEach((s,n)=>{const b=el(steps,'button',(n+1)+' '+(s.a.input==='search'?'搜索词':verb[s.a.kind]),!s.executed&&s.a.kind!=='preview'?'warn':'');b.onclick=()=>display(n)});
 el(steps,'button','结束').onclick=()=>display(r.steps.length);
 display(0);
}
function mark(pt,cls,width){
 const node=el($('frame'),'i','','mark '+cls);
 node.style.left=100*pt[0]/width+'%';node.style.top=100*pt[1]/824+'%';return node;
}
function display(i){
 const r=list[index],n=r.steps.length;
 step=Math.min(n,Math.max(0,i));const s=r.steps[step],v=s?s.before:r.final;
 $('back').disabled=step===0;$('forward').disabled=$('final').disabled=!s;
 for(const [idx,b] of Array.from($('steps').children).entries())b.setAttribute('aria-current',String(step===idx));
 const block=$('steps'),btn=block.children[step];
 block.scrollLeft+=btn.getBoundingClientRect().left-block.getBoundingClientRect().left-(block.clientWidth-btn.clientWidth)/2;
 text('stepLabel',s?'第 '+(step+1)+' / '+n+' 步 · 操作前':'最终画面');
 const pane=$('frame');pane.replaceChildren();pane.style.aspectRatio=r.width+' / 824';
 const img=el(pane,'img');img.alt=r.id+' · '+v.path;img.src=s?s.image:r.last;
 const caption=[v.path,v.popup?'弹窗已打开':'',r.width+' × 824','滚动位置 '+v.scroll+' px'].filter(Boolean);
 text('caption',caption.join('　·　'));$('legend').hidden=!s?.locs;
 $('facts').replaceChildren();$('reason').hidden=true;
 if(!s){
  text('action',status[r.status]);fact('页面路径',v.path);fact('页面切换',r.page_changes+' 次');fact('滚动查找',r.scroll_moves+' 次');fact('弹窗按钮',r.popup_clicks+' 次');
  fact('截图时间','末次操作后，刷新核验前');return;
 }
 if(s.rect){const c=s.rect,e=mark(c,'crop',r.width);e.style.width=(c[2]-c[0])*100/r.width+'%';e.style.height=(c[3]-c[1])*100/824+'%'}
 if(s.first_css)mark(s.first_css,'',r.width);if(s.second_css)mark(s.second_css,'refine',r.width);
 const a=s.a;
 const title=a.kind==='scroll'?(a.value<0?'向上滚动':'向下滚动'):[verb[a.kind],a.label,a.value].filter(Boolean).join(' · ');
 text('action',title);
 if(s.reason||!s.executed){
  const blocked=!s.executed&&!['preview','stop'].includes(a.kind);
  const info=$('reason');info.hidden=false;info.className=blocked?'bad':'warn';
  info.textContent=(blocked?'已拦截 · ':'')+(reason[s.reason]||s.reason||'未执行');
 }
 fact('规划动作',a.name);fact('当前状态',v.path+(v.popup?' · 弹窗':''));
 if('crossCheck' in a)fact('选项复核',a.crossCheck||'未取得有效回复');
 const change=[v.path!==s.after.path?'进入 '+s.after.path:'',v.popup!==s.after.popup?(s.after.popup?'弹窗打开':'弹窗关闭'):'',v.scroll!==s.after.scroll?v.scroll+' → '+s.after.scroll+' px':''].filter(Boolean);
 fact('执行结果',s.executed?[method[s.method],...change].join(' · '):'未操作页面');
 if(s.observed?.length){const e=s.observed.at(-1);fact('浏览器事件',[e.event,e.label,e.value].filter(Boolean).join(' · '))}
 if(s.locs)fact('首次落点',s.first_label||'未命中可用控件');
 if(s.locs>1)fact('二次落点',s.second_label||'未命中可用控件');
 if(s.excluded?.length)fact('已排除动作',s.excluded.join(' / '));
 fact('模型调用','4B × '+s.calls+'　0.8B × '+s.locs);
 fact('步骤耗时',duration(s.elapsed_ms)+' · 规划 '+duration(s.planner_ms));
}
for(const id of ['domain','outcome','intent'])$(id).onchange=()=>refresh();
$('case').onchange=()=>choose($('case').selectedIndex);
$('prev').onclick=()=>choose(index-1);$('next').onclick=()=>choose(index+1);
$('back').onclick=()=>display(step-1);$('forward').onclick=()=>display(step+1);$('final').onclick=()=>display(list[index].steps.length);
window.onhashchange=()=>{for(const k of ['domain','outcome','intent'])$(k).value='';refresh(location.hash.slice(1))};
refresh(location.hash.slice(1));
</script>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("report", type=Path)
    args = ap.parse_args()
    data = payload(args.run, args.report)
    out = args.report / "replay.html"
    mode = read(args.report / "audit.json")["mode"]
    title = {"main": "跨业务任务", "order": "相反顺序对照", "fresh": "多句式顺序任务",
             "extra": "追加顺序任务", "preview": "仅预览回归"}[mode]
    with out.open("x", encoding="utf8") as f:
        f.write(HTML.replace("跨页操作回放", title).replace("__PAYLOAD__", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")))
    print(len(data), "episodes rendered in", out)


if __name__ == "__main__":
    main()
