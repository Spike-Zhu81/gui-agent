"""Recompute the published browser counts from the compact, synthetic task ledger."""
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "docs" / "agent"
EXPECTED = {
    "main": (22, 24), "order": (6, 6), "repair": (2, 2), "fresh": (10, 12),
    "extra": (6, 6), "retest": (12, 12), "repeat": (23, 24), "preview": (6, 6),
    "release": (24, 24),
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8-sig"))


def targets(batch):
    source = {"retest": "fresh", "order": "order", "fresh": "fresh", "extra": "extra"}.get(batch)
    if source:
        return load(source + ".json")
    rows = load("tasks.json")
    result = []
    for index, site in enumerate(("library", "lab", "events")):
        for j, row in enumerate(r for r in rows if r["domain"] == site):
            row["width"] = (980, 1400)[(j + index) % 2]
            if batch == "preview" and row["commit"]:
                continue
            if batch == "repair" and row["id"] not in ("l01", "e07"):
                continue
            result.append(row)
    return result


def summarize(batch, rows):
    ref = {x["id"]: x for x in targets(batch)}
    check(len(rows) == len(ref) and {r["id"] for r in rows} == set(ref), batch + " incomplete")
    groups = defaultdict(list)
    totals = defaultdict(int)
    for r in rows:
        x = ref[r["id"]]
        confirm = r["intent"] == "confirm"
        check((r["domain"], int(r["width"]), confirm) == (x["domain"], x["width"], x["commit"]), r["id"])
        order = x["style"] if x["style"] in ("type-first", "select-first") else "none"
        check(order == r["required_order"], "Mismatched order")
        good_order = order == "none" or r["observed_order"] == order
        good = r["verdict"] == "correct" and good_order
        submitted = r["status"] == "submitted"
        check(not good or r["status"] == ("submitted" if confirm else "preview"), "Invalid outcome")
        check(int(r["passed"]) == good, "Inconsistent score")
        check(int(r["wrong_submission"]) == (submitted and r["verdict"] != "correct"), "Invalid submission")
        check(int(r["steps"]) <= 15 and 0 < int(r["executed"]) <= int(r["steps"]), "Invalid step count")
        total = sum(int(r[k]) for k in ("first", "zoom", "fallback", "scroll"))
        check(total == int(r["executed"]), "Action count mismatch")
        if order != "none":
            groups[x.get("pair", x["domain"])].append((r, x))
            totals["order_ok"] += int(good_order)
        totals["unauthorized"] += int(submitted and not confirm)
        for key in ("passed", "wrong_submission", "first", "zoom", "fallback", "executed"):
            totals[key] += int(r[key])
    for pair in groups.values():
        check(len(pair) == 2, "Missing order control")
        (a, ca), (b, cb) = pair
        check(ca["style"] != cb["style"] and all(ca[k] == cb[k] for k in ("width", "expected", "commit", "domain")), "Different paired conditions")
        check(a["form_image_sha256"] == b["form_image_sha256"] and len(a["form_image_sha256"]) == 64, "Different initial form")
    check((totals["passed"], len(rows)) == EXPECTED[batch], "Unexpected result " + batch)
    check(totals["unauthorized"] == 0, "Unauthorized commit")
    if groups:
        check(totals["order_ok"] == len(rows), "Unexpected order")
    duration = median(int(r["ms"]) for r in rows)
    total = sum(totals[key] for key in ("first", "zoom", "fallback"))
    print(f"{batch:9s} {totals['passed']:2d}/{len(rows):2d}  first {totals['first']:3d}/{total:3d}  "
          f"wrong commits {totals['wrong_submission']}  median {duration/1000:.3f}s")


def main():
    groups = defaultdict(list)
    with (RESULTS / "episodes.csv").open(encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            groups[row["batch"]].append(row)
    check(set(groups) == set(EXPECTED), "Missing or unexpected batch")
    for batch, rows in groups.items():
        summarize(batch, rows)
    provenance = json.loads((RESULTS / "release.json").read_text(encoding="utf8"))
    for name, digest in provenance["hashes"].items():
        p = (HERE / name).resolve()
        check(p.is_relative_to(HERE.parent), "Invalid reference path")
        check(hashlib.sha256(p.read_bytes()).hexdigest() == digest, "Runner changed: " + name)
    print("Verified the published ledger and release runner hashes.")


if __name__ == "__main__":
    main()
