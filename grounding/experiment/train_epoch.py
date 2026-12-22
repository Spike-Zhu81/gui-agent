"""Single-GPU, answer-only supervised LoRA training; all base weights frozen."""
import argparse
import json
import math
import random
import time
import importlib.metadata
import shutil
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from common import MODEL, REVISION, encode, load_model, load_rows, sha, to_gpu


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, default=Path('data/train.jsonl'))
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--steps', type=int, default=100)
    p.add_argument('--accum', type=int, default=4)
    p.add_argument('--max-pixels', type=int, default=262144)
    p.add_argument('--lr', type=float, default=1e-4)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--init-adapter',type=Path,help='Continue adapter weights with a fresh optimizer; not exact resume')
    p.add_argument('--memory-fraction',type=float,default=1.0)
    p.add_argument('--empty-cache-every',type=int,default=0)
    a = p.parse_args()
    if a.steps < 1 or a.accum < 1:
        p.error('steps and accum must be positive')
    if not 0 < a.memory_fraction <= 1 or a.empty_cache_every < 0:
        p.error('invalid memory controls')
    a.out.mkdir(parents=True, exist_ok=False)
    random.seed(a.seed)
    torch.manual_seed(a.seed)
    torch.cuda.manual_seed_all(a.seed)
    torch.cuda.set_per_process_memory_fraction(a.memory_fraction)
    rows = load_rows(a.data)
    assert len(rows)==5738 and a.steps==2869 and a.accum==2 and a.init_adapter is None
    assert len({r['id'] for r in rows})==len(rows)
    # Dataset order was shuffled and frozen by preparation; consume it once.
    model, processor = load_model(a.max_pixels)
    suffixes = ('q_proj', 'k_proj', 'v_proj', 'o_proj', 'in_proj_qkv', 'in_proj_z', 'out_proj',
                'gate_proj', 'up_proj', 'down_proj')
    targets = [name for name, module in model.named_modules()
               if 'language_model.layers.' in name and name.endswith(suffixes)
               and isinstance(module, torch.nn.Linear)]
    if not targets:
        raise RuntimeError('No language-only LoRA modules found')
    if a.init_adapter:
        from peft import PeftModel
        previous=json.loads((a.init_adapter.parent/'config.json').read_text())
        if (previous['model'],previous['revision'],previous['max_pixels'])!=(MODEL,REVISION,a.max_pixels):
            raise ValueError('Initial adapter settings mismatch')
        model=PeftModel.from_pretrained(model,str(a.init_adapter),is_trainable=True)
    else:
        model = get_peft_model(model, LoraConfig(r=8, lora_alpha=16, lora_dropout=0.05,
                              target_modules=targets, task_type='CAUSAL_LM', bias='none'))
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.config.use_cache = False
    trainable = [(name, param) for name, param in model.named_parameters() if param.requires_grad]
    assert all('lora_' in name and 'visual' not in name for name, _ in trainable)
    # LoRA B starts at zero; retain one full tensor to prove actual optimizer updates.
    check_name, check_param = next((n, v) for n, v in trainable if 'lora_B' in n)
    initial = check_param.detach().cpu().clone()
    config = {**vars(a), 'data': str(a.data), 'out': str(a.out), 'init_adapter':str(a.init_adapter) if a.init_adapter else None,
              'initial_adapter_sha256':sha(a.init_adapter/'adapter_model.safetensors') if a.init_adapter else None,
              'model': MODEL, 'revision': REVISION,
              'data_sha256': sha(a.data), 'train_examples': len(rows), 'target_modules': targets,
              'trainable_parameters': sum(v.numel() for _, v in trainable),
              'total_parameters': sum(v.numel() for v in model.parameters()),
              'dtype': 'bfloat16', 'vision_encoder_frozen': True, 'answer_only_loss': True}
    config.update(epochs=1,lora_r=8,lora_alpha=16,lora_dropout=0.05,warmup_steps=math.ceil(a.steps*0.10),minimum_lr_ratio=0.1,shuffle_seed=a.seed,order='pre-shuffled finite iterator',expected_presentations=5738)
    config['packages'] = {k: importlib.metadata.version(k) for k in ('torch','transformers','peft','huggingface-hub','pillow')}
    config['source_sha256'] = {p.name: sha(p) for p in Path(__file__).parent.glob('*.py')}
    (a.out/'source').mkdir()
    for source in Path(__file__).parent.glob('*.py'):
        shutil.copy2(source,a.out/'source'/source.name)
    (a.out / 'config.json').write_text(json.dumps(config, indent=2))
    print(json.dumps({k: config[k] for k in ('model', 'trainable_parameters', 'total_parameters')}), flush=True)
    optimizer = torch.optim.AdamW([v for _, v in trainable], lr=a.lr, weight_decay=0.01)
    model.train()
    iterator = iter(rows)
    torch.cuda.reset_peak_memory_stats()
    start = time.monotonic()
    first_loss, last_loss = None, None
    log = (a.out / 'train.jsonl').open('w')
    for step in range(1, a.steps + 1):
        optimizer.zero_grad(set_to_none=True)
        losses, sample_ids = [], []
        for _ in range(a.accum):
            row = next(iterator)
            batch = to_gpu(encode(processor, row, a.data.parent, training=True))
            out = model(**batch, use_cache=False)
            loss = out.loss
            if not torch.isfinite(loss):
                raise RuntimeError(f'Nonfinite loss on {row["id"]}')
            losses.append(loss.item())
            sample_ids.append(row['id'])
            (loss / a.accum).backward()
            del out, loss, batch
        norm = torch.nn.utils.clip_grad_norm_([v for _, v in trainable], 1.0, error_if_nonfinite=True)
        # Brief warmup then cosine decay; schedule fixed before any validation.
        warmup = math.ceil(a.steps * 0.10)
        scale = min(1.0, step / warmup) if step <= warmup else 0.1 + 0.9 * (1 + math.cos(math.pi * (step-warmup) / max(1,a.steps-warmup))) / 2
        for group in optimizer.param_groups:
            group['lr'] = a.lr * scale
        optimizer.step()
        if a.empty_cache_every and step % a.empty_cache_every == 0:
            torch.cuda.empty_cache()
        last_loss = sum(losses) / len(losses)
        first_loss = last_loss if first_loss is None else first_loss
        record = {'step': step, 'loss': last_loss, 'grad_norm': float(norm), 'lr': optimizer.param_groups[0]['lr'],
                  'elapsed_seconds': round(time.monotonic()-start, 2), 'sample_ids': sample_ids,
                  'peak_allocated_gib': torch.cuda.max_memory_allocated()/2**30,
                  'reserved_gib':torch.cuda.memory_reserved()/2**30}
        log.write(json.dumps(record)+'\n'); log.flush()
        if step % 500 == 0:
            checkpoint=a.out/'checkpoints'/f'step-{step:05d}';checkpoint.mkdir(parents=True,exist_ok=False)
            model.save_pretrained(checkpoint/'adapter')
            torch.save({'step':step,'optimizer':optimizer.state_dict(),'python_rng':random.getstate(),'torch_rng':torch.get_rng_state(),'cuda_rng':torch.cuda.get_rng_state_all(),'consumed_rows':step*a.accum},checkpoint/'training_state.pt')
        if step <= 3 or step % 10 == 0 or step == a.steps:
            print(json.dumps({k: v for k, v in record.items() if k != 'sample_ids'}), flush=True)
    assert next(iterator,None) is None
    log.close()
    delta = (check_param.detach().cpu() - initial).abs().max().item()
    if not delta > 0:
        raise RuntimeError('Weights did not change')
    model.save_pretrained(a.out / 'adapter')
    processor.save_pretrained(a.out / 'adapter')
    report = {'epochs':1,'unique_training_rows':len(rows),'completed_steps': a.steps, 'microbatches': a.steps*a.accum,
              'first_batch_loss': first_loss, 'last_batch_loss': last_loss,
              'checked_parameter': check_name, 'max_abs_parameter_change': delta,
              'peak_allocated_gib': torch.cuda.max_memory_allocated()/2**30,
              'peak_reserved_gib': torch.cuda.max_memory_reserved()/2**30,
              'seconds': time.monotonic()-start,
              'note': 'Training loss uses different batches; it is not held-out accuracy. Periodic recovery snapshots include optimizer and RNG state; final output is the completed one-epoch adapter.'}
    (a.out / 'result.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2), flush=True)


if __name__ == '__main__':
    main()
