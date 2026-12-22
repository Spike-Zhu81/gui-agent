"""Audit actual images used by the WSL runtime and their exclusion from held-out sets."""
import json,hashlib
from pathlib import Path
from PIL import Image
R=Path(__file__).resolve().parent;D=R/'data'
def rows(p):return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x]
def digest(p):
 with Image.open(p) as im:
  im=im.convert('RGB');data=im.tobytes()
  return {'size_and_pixels':hashlib.sha256(str(im.size).encode()+data).hexdigest(),'pixels_only':hashlib.sha256(data).hexdigest()}
def main():
 cache={}
 def pixels(p):
  p=p.resolve()
  if p not in cache:cache[p]=digest(p)
  return cache[p]
 heldout_ids=set();heldout_pixels=set()
 for path in (D/'val.jsonl',D/'test.jsonl',D/'adjacent-v1/dev.jsonl'):
  for r in rows(path):
   hashes=pixels(path.parent/r['image']);h=hashes['size_and_pixels']
   scheme='pixels_only' if r['id'].startswith('adjacent-v1:') else 'size_and_pixels'
   assert hashes[scheme]==r['image_sha256'],r['id']
   heldout_ids.add(r['id']);heldout_pixels.add(h)
 arms={}
 for arm in ('control','mixed'):
  rr=rows(D/f'adjacent-v1-{arm}.jsonl')
  for r in rr:
   hashes=pixels(D/r['image']);h=hashes['size_and_pixels']
   scheme='pixels_only' if r['id'].startswith('adjacent-v1:') else 'size_and_pixels'
   assert hashes[scheme]==r['image_sha256'],r['id']
   assert r['id'] not in heldout_ids and h not in heldout_pixels,r['id']
  arms[arm]={'rows':len(rr),'unique_images':len({r['image'] for r in rr}),'heldout_id_overlap':0,'heldout_pixel_overlap':0}
 result={'root':str(R),'arms':arms,'unique_images_rehashed':len(cache),'all_image_pixels_match_dataset_records':True,'canonical_comparison':'sha256(str(RGB_image.size) + RGB_pixel_bytes)','historical_record_schemes':{'public':'size_and_pixels','adjacent-v1':'pixels_only'}}
 out=R/'outputs/adjacent-low-lr-v1-image-audit.json';out.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
