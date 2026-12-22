"""Prepare a separate, portable run from locally trained reference adapters."""
import json
import shutil
from pathlib import Path

from common import MODEL, REVISION, sha


def initialize(root):
    reference = root.parent / "docs/results/plan.json"
    plan = json.loads(reference.read_text(encoding="utf-8"))
    if (plan["model"], plan["revision"]) != (MODEL, REVISION):
        raise ValueError("Unexpected base revision")
    run = root / "outputs" / plan["experiment"]
    if run.exists():
        raise FileExistsError(f"Run already exists: {run}. Use a fresh working copy.")
    for name in plan["historical_adapter_hashes"]:
        adapter = root / plan["model_ids"][name]
        cfg = json.loads((adapter.parent / "config.json").read_text(encoding="utf-8"))
        if (cfg["model"], cfg["revision"], cfg["max_pixels"]) != (MODEL, REVISION, plan["max_pixels"]):
            raise ValueError(f"Incompatible reference adapter: {name}")
        plan["historical_adapter_hashes"][name] = sha(adapter / "adapter_model.safetensors")
    plan["reference_plan_sha256"] = sha(reference)
    plan["run_type"] = "Independent reproduction with locally trained reference adapters"
    plan.pop("created_date", None)
    run.mkdir(parents=True, exist_ok=False)
    (run / "audit").mkdir()
    (run / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    source = run / "source"
    source.mkdir()
    for file in [root / "common.py", *sorted((root / "experiment").glob("*.py"))]:
        shutil.copyfile(file, source / file.name)
    return run


if __name__ == "__main__":
    print(initialize(Path(__file__).resolve().parent))
