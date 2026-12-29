"""Offline Qwen3.5 locator, one JSON message per line. No HTTP listener."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
GROUNDING = HERE.parent / "grounding"
sys.path.insert(0, str(GROUNDING))
import common as c

if __package__:
    from .confidence import digit_ids, features
else:
    from confidence import digit_ids, features


def adapter_path(env):
    root = Path(env.get("GUI_AGENT_EXPERIMENT") or GROUNDING / "outputs/full-epoch-001")
    return Path(env.get("GUI_AGENT_ADAPTER") or root / "frozen/adapter").expanduser().resolve()


def window(size, point):
    """One-third viewport crop. Aim 75% down its vertical axis, then clamp at edges."""
    if point is None or c.parse_point(json.dumps(point)) is None:
        raise ValueError("Invalid crop anchor")
    w, h = size
    dx, dy = max(1, round(w / 3)), max(1, round(h / 3))
    left = max(0, min(w - dx, round(point[0] * w / 1000 - dx / 2)))
    top = max(0, min(h - dy, round(point[1] * h / 1000 - dy * 0.75)))
    return left, top, left + dx, top + dy


def remap(size, rect, point):
    """Map a normalized crop prediction to the original 0..1000 coordinate system."""
    if point is None:
        return None
    x, y, right, bottom = rect
    w, h = size
    return [(1000 * x + (right - x) * point[0]) / w,
            (1000 * y + (bottom - y) * point[1]) / h]


def emit(record):
    print(json.dumps(record, ensure_ascii=True, allow_nan=False), flush=True)


def main():
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
    plan = json.loads((HERE / "config.json").read_text(encoding="utf8"))
    adapter = adapter_path(os.environ)
    weights = adapter / "adapter_model.safetensors"
    if not weights.is_file() or not (adapter / "adapter_config.json").is_file():
        raise FileNotFoundError("Set GUI_AGENT_ADAPTER to a local PEFT adapter directory")
    adapter_sha = c.sha(weights)

    from PIL import Image
    import torch
    import transformers

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required for the local visual locator")
    torch.cuda.set_per_process_memory_fraction(.48)
    model, proc = c.load_model(524288, str(adapter))
    model.eval()
    digits = digit_ids(proc.tokenizer)
    emit(dict(ready=True, adapter=adapter_sha, model=c.MODEL, revision=c.REVISION,
              torch=torch.__version__, gpu=torch.cuda.get_device_name(),
              transformers=transformers.__version__, common=c.sha(GROUNDING / "common.py"),
              pixels=524288))

    @torch.inference_mode()
    def locate(blob, text, first=None):
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        start = time.perf_counter()
        with Image.open(io.BytesIO(base64.b64decode(blob, validate=True))) as image:
            if image.format != "PNG" or image.width not in plan["widths"] or image.height != plan["height"]:
                raise ValueError("Expected an in-scope viewport PNG")
            rgb = image.convert("RGB")
        crop = None
        im = rgb
        if first is not None:
            crop = window(rgb.size, first)
            im = rgb.crop(crop)
            im = im.resize((im.width * 3, im.height * 3), Image.Resampling.BICUBIC)
        batch = c.encode_image(proc, im, text)
        _, gh, gw = batch["image_grid_thw"][0].tolist()
        tokens = gh * gw // proc.image_processor.merge_size**2
        batch = c.to_gpu(batch)
        diag = first is None
        out = model.generate(**batch, max_new_tokens=128, do_sample=False, use_cache=True,
                             return_dict_in_generate=diag, output_scores=diag)
        ids = (out.sequences if diag else out)[0, batch["input_ids"].shape[1]:].tolist()
        raw = proc.decode(ids, skip_special_tokens=True)
        point = c.parse_compat_point(raw)
        f = features(raw, ids, out.scores, proc.tokenizer, digits) if diag else None
        torch.cuda.synchronize()
        return dict(point=remap(rgb.size, crop, point) if crop else point, raw=raw, rect=crop,
                    p_min=f["p_min"] if f else None, entropy=f["entropy_mean"] if f else None,
                    elapsed_ms=round(1000 * (time.perf_counter() - start), 2),
                    allocated_gib=torch.cuda.max_memory_allocated() / 2**30, visual_tokens=tokens)

    for line in sys.stdin:
        if len(line) > 4_000_000:
            raise ValueError("Oversized request")
        req = json.loads(line)
        if req.get("quit"):
            break
        if set(req) != {"image", "instruction", "first"} or not 0 < len(req["instruction"]) < 256:
            raise ValueError("Unexpected request")
        emit(locate(req["image"], req["instruction"], req["first"]))


if __name__ == "__main__":
    main()
