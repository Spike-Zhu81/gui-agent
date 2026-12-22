"""No GPU/model loading: parser semantics and one-epoch schedule contracts."""
import math,json
from pathlib import Path
from common import parse_point,parse_compat_point,hit
from evaluate_final import strict_point
assert strict_point('[500, 300]')==[500,300]
for x in ('[500.0,300]','[true,300]','[1001,300]','[NaN,300]','```json\n[500,300]\n```','Answer: [500,300]','[1,2,3]'):
 assert strict_point(x) is None,x
assert parse_compat_point('{"bbox_2d":[400,200,600,400]}')==[500,300]
assert parse_compat_point('[{"bbox_2d":[400,200,600,400]}]')==[500,300]
assert parse_compat_point('```json\n[500,300]\n```')==[500,300]
assert parse_compat_point('{"x":500,"y":300}')==[500,300]
assert parse_compat_point('{"bbox_2d":[600,400,400,200]}') is None
assert parse_compat_point('[true,300]') is None
assert hit([500,300],[.4,.2,.6,.4]) and not hit(None,[.4,.2,.6,.4])
plan=json.loads((Path(__file__).resolve().parent.parent/'plan.json').read_text())
assert plan['steps']*plan['accum']==plan['train_count']==5738
assert math.ceil(plan['steps']*.1)==plan['warmup_steps']==287
assert plan['evaluation']['max_new_tokens']==128
print('Parser, metric, single-epoch and fixed-protocol contracts passed')
