"""Check the published aggregate evidence without downloading data or running a model."""
import hashlib
import json
import math
from pathlib import Path

DOCS = Path(__file__).resolve().parent / "docs"
RESULTS = DOCS / "results"


def read(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    plan, lock, summary = map(read, ("plan.json", "manifest.json", "summary.json"))
    assert digest(RESULTS / "manifest.json") == summary["frozen_manifest_sha256"]
    assert digest(RESULTS / "plan.json") == lock["plan_sha256"]
    assert lock["evaluation_protocol"] == plan["evaluation"]
    assert lock["selection_rule"] == plan["selection"]
    assert lock["browser_used_in_selection"] is False
    assert not any(read("data-audit.json")["heldout_image_intersections"].values())
    train = read("training.json")
    assert train["unique_training_rows"] == plan["train_count"] == plan["steps"] * plan["accum"]
    scores = {(r["model"], r["split"]): r for r in summary["scores"]}
    assert len(scores) == len(summary["scores"])
    for row in scores.values():
        assert math.isclose(row["hits"] / row["count"], row["hit_rate"])
        assert math.isclose(row["strict_format_count"] / row["count"], row["strict_format_rate"])
    ranking = []
    for i, name in enumerate(plan["model_ids"]):
        public, dev, combined = (scores[name, split] for split in ("public", "dev", "validation_combined"))
        assert (public["count"], dev["count"]) == (628, 64)
        for key in ("count", "hits", "strict_format_count"):
            assert public[key] + dev[key] == combined[key]
        ranking.append((-combined["hits"], -public["hits"], -combined["strict_format_count"], i, name))
    ordered = [entry[-1] for entry in sorted(ranking)]
    assert ordered == [row["candidate"] for row in lock["ranked_candidates"]]
    winner = ordered[0]
    assert winner == lock["winner"] == summary["winner"]
    assert {name for name, split in scores if split == "test"} == {"base", winner}
    base, tuned = (scores[name, "test"] for name in ("base", winner))
    assert base["count"] == tuned["count"] == plan["test_count"]
    gain = (tuned["hit_rate"] - base["hit_rate"]) * 100
    assert math.isclose(gain, summary["final_test_gain_percentage_points"])
    case = json.loads((DOCS / "click-example.json").read_text(encoding="utf-8"))
    assert digest(DOCS / case["image"]) == case["image_sha256"]
    x, y = case["prediction"]["point"]
    left, top, right, bottom = case["reference"]["bbox"]
    assert left <= x / 1000 <= right and top <= y / 1000 <= bottom
    assert case["state"]["selectedId"] == case["target_id"] and case["success"]
    print(f"{winner}: {tuned['hits']}/{tuned['count']} hits, {gain:+.2f} percentage points vs. base")
    print("Published totals, selection order and synthetic click example are consistent.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to enable integrity checks")
    verify()
