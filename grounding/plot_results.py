"""Export descriptive pilot metrics; no iid confidence intervals for repeated screenshots."""
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('.'));a=p.parse_args()
    reports=[json.loads((a.root/'outputs'/f'{s}-comparison.json').read_text()) for s in ('val','test')]
    fig,axes=plt.subplots(1,2,figsize=(10,4.5),layout='constrained')
    for ax,key,title in zip(axes,('strict_accuracy','valid_format_rate'),('Point-in-box accuracy (strict JSON)','Valid output format')):
        for offset,version,color in ((-.18,'before','#8495a5'),(.18,'after','#1879b7')):
            values=[100*r[version][key] for r in reports]
            bars=ax.bar([offset,1+offset],values,width=.34,label='Base' if version=='before' else 'LoRA',color=color)
            ax.bar_label(bars,labels=[f'{v:.1f}%' for v in values],padding=3,fontsize=10)
        ax.set_xticks([0,1],['Validation (128 instructions)','Pilot test (256 instructions)'],fontsize=9)
        ax.set_ylim(0,112);ax.set_ylabel('Percent');ax.set_title(title,fontsize=12)
        ax.spines[['top','right']].set_visible(False)
    axes[0].legend(frameon=False)
    fig.suptitle('Qwen3.5-0.8B: fixed-budget GUI grounding pilot',fontsize=14)
    fig.text(.5,-.035,'Custom application split; repeated screenshots; offline localization, not browser task success.',ha='center',fontsize=9)
    fig.savefig(a.root/'outputs/pilot-metrics.png',dpi=180,bbox_inches='tight')


if __name__=='__main__':main()
