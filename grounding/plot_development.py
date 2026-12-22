"""Show the stronger baseline and development comparison with explicit conditions."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


root=Path('outputs')
compat=json.loads((root/'val-compat-comparison.json').read_text())
dev=json.loads((root/'development-comparison.json').read_text())
fig,axes=plt.subplots(1,2,figsize=(10,4.8),layout='constrained')
for ax,report,labels,title in [
    (axes[0],compat,['Base model','LoRA: 400 examples'],'Same compatibility parser / 128 output tokens'),
    (axes[1],dev,['LoRA: 400 examples','LoRA: 1,000 examples\nfiltered training data'],'Same strict parser / 32 output tokens')]:
    vals=[report[k]['accuracy']*100 for k in ('before','after')]
    bars=ax.bar(labels,vals,color=['#8495a5','#1879b7'],width=.55)
    ax.bar_label(bars,labels=[f"{report[k]['hits']}/128 ({v:.1f}%)" for k,v in zip(('before','after'),vals)],padding=4)
    ax.set_ylim(0,100);ax.set_ylabel('Point-in-box accuracy (%)');ax.set_title(title,fontsize=11)
    ax.spines[['top','right']].set_visible(False)
fig.suptitle('GUI grounding: validation diagnostics',fontsize=14)
fig.text(.5,-.04,'128 instructions / 10 screenshots. Development evidence only; not online task success or an official benchmark.',ha='center',fontsize=9)
fig.savefig(root/'development-metrics.png',dpi=180,bbox_inches='tight')
