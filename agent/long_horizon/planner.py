"""Offline Qwen3.5-4B next-action scoring. One request per line, no browser access."""

import argparse
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
from string import ascii_uppercase as LETTERS
import sys
import time

SYSTEM = (
    "You control a browser. Choose the most useful next visible action for the user's goal. "
    "Decide the order yourself. Follow the constraints and current information, avoid repeating ineffective actions. "
    "Return one option letter."
)


class RequestError(ValueError):
    """Only fixed error messages can be returned to the caller."""


def encode(tokenizer, data):
    if not isinstance(data, dict) or set(data) != {"goal", "text", "history", "controls"}:
        raise RequestError("invalid data keys")
    history, controls = data["history"], data["controls"]
    if not (isinstance(data["goal"], str) and isinstance(data["text"], str)
            and isinstance(history, list) and all(isinstance(s, str) for s in history)):
        raise RequestError("expected goal, text and a list of history strings")
    if not isinstance(controls, list) or not 1 <= len(controls) <= len(LETTERS):
        raise RequestError("expected 1 to 26 controls")
    items = []
    for letter, control in zip(LETTERS, controls):
        if not (isinstance(control, dict) and control.get("kind") == "button"
                and isinstance(control.get("label"), str) and control["label"].strip()):
            raise RequestError("expected labeled buttons")
        items.append(f"{letter}. button {control['label']}")
    past = "; ".join(history) or "none"
    user = f"Goal: {data['goal']}\n{data['text']}\nRecent: {past}\nActions:\n" + "\n".join(items)
    ids = tokenizer.apply_chat_template(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        tokenize=True, add_generation_prompt=True, enable_thinking=False, return_dict=False,
    )
    if not 0 < len(ids) < 2048:
        raise RequestError("prompt must contain 1 to 2047 tokens")
    return ids, LETTERS[:len(items)]


def check_base(path):
    if not (path / "config.json").is_file() or (path / "adapter_config.json").exists():
        raise ValueError("expected a local base model directory")
    if (path / "model.safetensors").is_file():
        return
    index = path / "model.safetensors.index.json"
    if not index.is_file():
        raise ValueError("expected local safetensors")
    shards = set(json.loads(index.read_text(encoding="utf8"))["weight_map"].values())
    if not shards or any(Path(s).name != s or not s.endswith(".safetensors")
                         or not (path / s).is_file() for s in shards):
        raise ValueError("invalid or missing local safetensors shards")


def attach_v5(model, path):
    from peft import LoraConfig, get_peft_model, get_peft_model_state_dict, set_peft_model_state_dict
    from safetensors.torch import load_file

    # Construct the known architecture locally. Never resolve the adapter's source model.
    cfg = LoraConfig(
        task_type="CAUSAL_LM", inference_mode=True, r=8, lora_alpha=16,
        layers_to_transform=[27, 31], bias="none", lora_dropout=0.0,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "down_proj", "up_proj"],
    )
    model = get_peft_model(model, cfg)
    weights = load_file(str(path / "adapter_model.safetensors"), device="cpu")
    expected = get_peft_model_state_dict(model, save_embedding_layers=False)
    if weights.keys() != expected.keys() or any(weights[k].shape != v.shape for k, v in expected.items()):
        raise ValueError("expected a V5-compatible adapter")
    status = set_peft_model_state_dict(model, weights)
    if status.unexpected_keys or any("lora_" in k for k in status.missing_keys):
        raise ValueError("adapter not fully loaded")
    return model


class Planner:
    def __init__(self, base, adapter):
        check_base(base)
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                          HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
        import torch
        from transformers import AutoTokenizer, BitsAndBytesConfig, Qwen3_5ForCausalLM

        self.torch = torch
        torch.manual_seed(9021)
        self.tokenizer = AutoTokenizer.from_pretrained(base, local_files_only=True, trust_remote_code=False)
        tokens = [self.tokenizer.encode(c, add_special_tokens=False) for c in LETTERS]
        if any(len(t) != 1 for t in tokens) or len({t[0] for t in tokens}) != len(LETTERS):
            raise ValueError("each action needs a unique single token")
        self.choice_ids = [t[0] for t in tokens]
        quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                  bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16)
        self.body, info = Qwen3_5ForCausalLM.from_pretrained(
            base, local_files_only=True, use_safetensors=True, dtype=torch.bfloat16,
            quantization_config=quant, device_map={"": "cuda:0"}, attn_implementation="sdpa",
            output_loading_info=True,
        )
        if info["missing_keys"] or info["mismatched_keys"]:
            raise ValueError("incomplete base weights")
        self.body.requires_grad_(False).eval()
        self.adapter = attach_v5(self.body, adapter) if adapter else None
        self.layers = [m for m in self.body.modules() if hasattr(m, "lora_A")]
        if self.adapter is not None and not self.layers:
            raise ValueError("no active adapter layers")

    def score(self, data, enabled):
        torch = self.torch
        if self.adapter is not None:
            tuner = self.adapter.base_model
            if enabled:
                tuner.enable_adapter_layers()
            else:
                tuner.disable_adapter_layers()
            self.adapter.requires_grad_(False).eval()
            if any(m.merged or m.disable_adapters == enabled for m in self.layers):
                raise RuntimeError("adapter state mismatch")
        torch.cuda.synchronize()
        start = time.perf_counter()
        ids, options = encode(self.tokenizer, data)
        with torch.inference_mode():
            x = torch.tensor([ids], device="cuda:0")
            choices = torch.tensor(self.choice_ids[:len(options)], device="cuda:0")
            torch.cuda.synchronize()
            forward = time.perf_counter()
            hidden = self.body.model(input_ids=x, use_cache=False).last_hidden_state[0, -1]
            scores = (self.body.lm_head.weight[choices] @ hidden).float()
            p = torch.softmax(scores, dim=0).tolist()
            index = int(scores.argmax())
        torch.cuda.synchronize()
        end = time.perf_counter()
        return dict(index=index, p=p, letter=options[index], enabled=enabled, n_tokens=len(ids),
                    ms=round(1000 * (end - start), 3), forward_ms=round(1000 * (end - forward), 3))


def serve(planner, source, output):
    def emit(record):
        print(json.dumps(record, allow_nan=False), file=output, flush=True)

    available = planner.adapter is not None
    emit(dict(ready=True, adapter=available))
    for line in source:
        try:
            req = json.loads(line)
            if req == {"quit": True}:
                return
            if not (isinstance(req, dict) and set(req) == {"lora", "role", "data"}
                    and req["role"] == "nav" and type(req["lora"]) is bool):
                raise RequestError("expected nav request with boolean lora")
            if req["lora"] and not available:
                raise RequestError("no adapter loaded")
            emit(planner.score(req["data"], req["lora"]))
        except RequestError as error:
            emit({"error": str(error)})
        except json.JSONDecodeError:
            emit({"error": "invalid JSON"})
        except Exception:
            emit({"error": "scoring failed"})
            return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="Local Qwen3.5-4B directory")
    parser.add_argument("--adapter", type=Path, help="Local V5-compatible adapter directory")
    args = parser.parse_args()
    output = sys.stdout
    sys.stdin.reconfigure(encoding="utf8")
    with redirect_stdout(sys.stderr):
        try:
            planner = Planner(args.base, args.adapter)
        except Exception as error:
            print(json.dumps(dict(ready=False, error=type(error).__name__)), file=output, flush=True)
            return 1
        return serve(planner, sys.stdin, output)


if __name__ == "__main__":
    sys.exit(main())
