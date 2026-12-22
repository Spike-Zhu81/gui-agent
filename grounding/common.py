import hashlib
import json
import math
import re
from pathlib import Path

MODEL = 'Qwen/Qwen3.5-0.8B'
REVISION = '2fc06364715b967f1860aea9cf38778875588b17'
PROMPT = ('Locate the UI element described below in the screenshot. '
          'Return ONLY a JSON array [x, y] for the center of the element. '
          'Coordinates are integers from 0 to 1000, normalized to the full image: '
          'top-left [0,0], bottom-right [1000,1000].\nTarget: {instruction}')


def load_rows(path, limit=0):
    rows = [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]
    return rows[:limit] if limit else rows


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parse_point(text):
    # Strict format: malformed/out-of-range predictions count as misses, never clipped.
    try:
        p = json.loads(text.strip())
        if (not isinstance(p, list) or len(p) != 2 or
                any(type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1000 for v in p)):
            return None
        return p
    except (ValueError, TypeError):
        return None


def hit(point, bbox):
    return point is not None and bbox[0] <= point[0]/1000 <= bbox[2] and bbox[1] <= point[1]/1000 <= bbox[3]


def parse_compat_point(text):
    """Engineering-only diagnostic: accept native point/bbox JSON, no guessing/clipping."""
    cleaned = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip())
    try:
        value = json.loads(cleaned)
    except (ValueError, TypeError):
        return None
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        value = value[0]
    if isinstance(value, list) and len(value) == 4:
        value = {'bbox_2d':value}
    if isinstance(value, dict):
        if 'bbox_2d' in value:
            box = value['bbox_2d']
            if not isinstance(box,list) or len(box)!=4:
                return None
            if parse_point(json.dumps(box[:2])) is None or parse_point(json.dumps(box[2:])) is None:
                return None
            if box[0]>=box[2] or box[1]>=box[3]:
                return None
            value=[(box[0]+box[2])/2,(box[1]+box[3])/2]
        elif 'x' in value and 'y' in value:
            value=[value['x'],value['y']]
        elif 'point' in value:
            value=value['point']
    return parse_point(json.dumps(value))


def encode(processor, row, root, training=False):
    from PIL import Image
    with Image.open(Path(root) / row['image']) as im:
        im = im.convert('RGB')
        return encode_image(processor, im, row['instruction'], row['target'] if training else None)


def encode_image(processor, im, instruction, target=None):
    import torch
    messages = [{'role': 'user', 'content': [
            {'type': 'image', 'image': im},
            {'type': 'text', 'text': PROMPT.format(instruction=instruction)}]}]
    prompt = processor.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                               enable_thinking=False, return_dict=True, return_tensors='pt')
    if target is None:
        return prompt
    messages.append({'role': 'assistant', 'content': [{'type': 'text', 'text': json.dumps(target)}]})
    batch = processor.apply_chat_template(messages, tokenize=True, add_generation_prompt=False,
                                              enable_thinking=False, return_dict=True, return_tensors='pt')
    n = prompt['input_ids'].shape[1]
    if not torch.equal(batch['input_ids'][:, :n], prompt['input_ids']):
        raise ValueError('Chat-template prefix mismatch: cannot safely mask labels')
    labels = batch['input_ids'].clone()
    labels[:, :n] = -100
    if not (labels != -100).any():
        raise ValueError('No supervised answer tokens')
    batch['labels'] = labels
    return batch


def load_model(max_pixels, adapter=None):
    import torch
    from transformers import AutoProcessor, AutoModelForImageTextToText
    processor = AutoProcessor.from_pretrained(MODEL, revision=REVISION,
                                             min_pixels=65536, max_pixels=max_pixels)
    model = AutoModelForImageTextToText.from_pretrained(MODEL, revision=REVISION,
                         dtype=torch.bfloat16, attn_implementation='sdpa').to('cuda')
    if adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter)
    return model, processor


def to_gpu(batch):
    import torch
    return {k: v.to('cuda', dtype=torch.bfloat16 if v.is_floating_point() else v.dtype)
            for k, v in batch.items()}
