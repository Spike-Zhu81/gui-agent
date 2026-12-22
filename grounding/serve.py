"""Loopback-only screenshot locator with auditable image and coordinate metadata."""
import argparse
import base64
import hashlib
import io
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import torch
from PIL import Image
from common import (
    MODEL, REVISION, PROMPT, load_model, encode_image, to_gpu,
    parse_point, parse_compat_point, sha,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--max-pixels", type=int, default=524288)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--parser", choices=["strict", "compat"], default="strict")
    parser.add_argument("--max-new-tokens", type=int, default=32)
    args = parser.parse_args()
    if args.max_pixels < 65536 or args.max_new_tokens < 1:
        parser.error("max-pixels must be at least 65536 and output budget must be positive")

    training_pixels = None
    adapter_hash = None
    if args.adapter:
        config = json.loads((args.adapter.parent / "config.json").read_text())
        if (config["model"], config["revision"]) != (MODEL, REVISION):
            raise ValueError("Adapter base model or revision mismatch")
        training_pixels = config["max_pixels"]
        adapter_hash = sha(args.adapter / "adapter_model.safetensors")

    model, processor = load_model(args.max_pixels, str(args.adapter) if args.adapter else None)
    model.eval()
    patch_size = processor.image_processor.patch_size
    merge_size = processor.image_processor.merge_size
    metadata = {
        "model": MODEL,
        "revision": REVISION,
        "adapter": str(args.adapter) if args.adapter else None,
        "adapter_sha256": adapter_hash,
        "training_max_pixels": training_pixels,
        "max_pixels": args.max_pixels,
        "min_pixels": 65536,
        "patch_size": patch_size,
        "merge_size": merge_size,
        "parser": args.parser,
        "parser_version": 2,
        "max_new_tokens": args.max_new_tokens,
        "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest(),
        "source_sha256": {name: sha(Path(__file__).parent / name) for name in ("serve.py", "common.py")},
    }

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, data):
            payload = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            self.reply(200 if self.path == "/health" else 404, metadata)

        def do_POST(self):
            if self.path != "/locate":
                self.reply(404, {"error": "Not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8_000_000:
                self.reply(413, {"error": "Invalid request size"})
                return
            try:
                data = json.loads(self.rfile.read(length))
                instruction = data["instruction"]
                if not isinstance(instruction, str) or not 0 < len(instruction) <= 1000:
                    raise ValueError("Invalid instruction")
                torch.cuda.synchronize()
                request_started = time.monotonic()
                torch.cuda.reset_peak_memory_stats()
                raw_image = base64.b64decode(data["image_base64"], validate=True)
                with Image.open(io.BytesIO(raw_image)) as image:
                    image = image.convert("RGB")
                    original_size = list(image.size)
                    batch = encode_image(processor, image, instruction)
                grid = batch["image_grid_thw"].tolist()
                if len(grid) != 1 or grid[0][0] != 1:
                    raise ValueError("Expected exactly one still image")
                _, grid_height, grid_width = grid[0]
                image_info = {
                    "original_size": original_size,
                    "processed_size": [grid_width * patch_size, grid_height * patch_size],
                    "image_grid_thw": grid,
                    "patch_size": patch_size,
                    "merge_size": merge_size,
                    "visual_tokens": grid_height * grid_width // (merge_size ** 2),
                }
                batch = to_gpu(batch)
                torch.cuda.synchronize()
                generation_started = time.monotonic()
                with torch.inference_mode():
                    output = model.generate(
                        **batch, max_new_tokens=args.max_new_tokens, do_sample=False, use_cache=True
                    )
                torch.cuda.synchronize()
                generated = processor.decode(
                    output[0, batch["input_ids"].shape[1]:], skip_special_tokens=True
                )
                point_parser = parse_point if args.parser == "strict" else parse_compat_point
                self.reply(200, {
                    "point": point_parser(generated),
                    "raw": generated,
                    "generation_seconds": time.monotonic() - generation_started,
                    "request_seconds": time.monotonic() - request_started,
                    "image_info": image_info,
                    "peak_allocated_gib": torch.cuda.max_memory_allocated() / 2 ** 30,
                    "peak_reserved_gib": torch.cuda.max_memory_reserved() / 2 ** 30,
                })
            except (ValueError, KeyError, OSError) as error:
                self.reply(400, {"error": str(error)})

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", args.port), Handler)
    print(
        f"Locator ready on http://127.0.0.1:{args.port}; "
        f"adapter={args.adapter}; max_pixels={args.max_pixels}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
