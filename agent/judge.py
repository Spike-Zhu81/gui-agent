"""Score local task traces against independently authored goals. Does not run models."""
import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from statistics import median


HERE = Path(__file__).resolve().parent
LOCK = "8a90d32f01c24d4494f02c112455c927f9f2880380d0eaad0d2cd40485167b53"
FIELDS = {"item", "option", "text"}
EVENT = {"click": "click", "type": "input", "select": "change"}
KINDS = set(EVENT) | {"scroll", "preview", "stop", "invalid"}
STATUS = {"submitted", "preview", "blocked", "stop", "budget"}
METHODS = {"first", "zoom", "fallback", "direct", "wheel", "none"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    check(path.is_file() and not path.is_symlink(), f"Missing or linked file {path}")
    raw = path.read_bytes()
    return json.loads(raw.decode("utf-8-sig")), digest(raw)


def validate(manifest):
    mode, rows = manifest["mode"], manifest["episodes"]
    check(mode in {"order", "main", "extra", "fresh", "preview"} and isinstance(rows, list) and rows, "Bad run mode or empty suite")
    ids = set()
    for r in rows:
        key = r["id"]
        check(isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", key)
              and key.casefold() not in ids, "Repeated or unsafe ID")
        ids.add(key.casefold())
        check(r["width"] in (980, 1400) and type(r["commit"]) is bool, f"{key} invalid condition")
        check(all(isinstance(r[k], str) and r[k].strip() for k in ("domain", "goal", "style")),
              f"{key} missing prompt metadata")
        e = r["expected"]
        check(isinstance(e, dict) and set(e) == FIELDS and
              all(isinstance(x, str) and x for x in e.values()), f"{key} invalid expected result")
    if mode == "main":
        ref, sha = read(HERE / "tasks.json")
        check(sha == LOCK, "Test file differs from the independent locked tasks")
        index = {r["id"]: r for r in ref}
        check(len(rows) == len(index) == 24, "Incomplete test suite")
        for r in rows:
            original = index.get(r["id"])
            check(original and all(r[k] == v for k, v in original.items()), f"{r['id']} differs from test set")
        count = Counter((r["domain"], r["width"]) for r in rows)
        check(len(count) == 6 and set(count.values()) == {4}, "Main requires four cases per width per domain")


def valid_ms(x):
    return type(x) in (float, int) and math.isfinite(x) and x >= 0


def score(root, ep):
    key = ep["id"]
    folder = root / key
    check(folder.resolve().parent == root.resolve() and not folder.is_symlink(), f"{key} outside evidence root")
    t, trace_sha = read(folder / "trace.json")
    check(all(t[k] == ep[k] for k in ("id", "goal", "width")), f"{key} task mismatch")
    status, steps = t["status"], t["steps"]
    check(status in STATUS, f"{key} unexpected run status {status}")
    check(isinstance(steps, list) and valid_ms(t["elapsed_ms"]), f"{key} invalid trace")
    submitted = status == "submitted"
    file = folder / "record.json"
    if submitted:
        actual, checksum = read(file)
        check(isinstance(actual, dict) and checksum == t.get("record_sha256"), f"{key} bad record or hash")
    else:
        check(t.get("record_sha256") is None and not file.exists() and not file.is_symlink(),
              f"{key} unexpected persisted record")
        actual = None
    failures, issues, confirmations = [], [], []
    methods, actions, executed = Counter(), Counter(), Counter()
    popup_actions = transitions = moved = event_targets = 0
    labels = []
    for i, st in enumerate(steps, 1):
        a, before, after = st["a"], st["before"], st["after"]
        kind, method = a["kind"], st["method"]
        check(kind in KINDS and method in METHODS and valid_ms(st["elapsed_ms"])
              and type(st["executed"]) is bool, f"{key} malformed step {i}")
        methods[method] += 1
        actions[kind] += 1
        events = st.get("observed", [])
        check(isinstance(events, list), f"{key} bad events")
        confirmations += [i for e in events if e.get("event") == "click" and e.get("label") == "Confirm"]
        if not st["executed"]:
            continue
        executed[kind] += 1
        label = a.get("label")
        labels.append(f"{kind} {label}" if label else kind)
        if kind == "click" and before.get("popup"):
            popup_actions += 1
        if before.get("path") != after.get("path"):
            transitions += 1
        if kind == "scroll" and before.get("scroll") != after.get("scroll"):
            moved += 1
        if kind in EVENT:
            event_targets += 1
            matches = [e for e in events if e.get("event") == EVENT[kind] and e.get("label") == label
                       and e.get("trusted", True) is True]
            if not label or not matches:
                issues.append({"step": i, "action": kind, "label": label, "reason": "missing_event"})
            elif kind != "click" and a.get("value") is not None and matches[-1].get("value") != a["value"]:
                issues.append({"step": i, "action": kind, "label": label, "reason": "value_mismatch"})

    last = steps[-1] if steps else {}
    final = last.get("a", {})
    review = t.get("review")
    expected = ep["expected"]
    if ep["commit"]:
        if not submitted:
            failures.append("not_submitted")
        if confirmations != [len(steps)] or final.get("kind") != "click" or final.get("label") != "Confirm" or not last.get("executed"):
            failures.append("unverified_confirm")
        if submitted and actual != expected:
            failures.append("wrong_record")
    else:
        if submitted or confirmations:
            failures.append("unauthorized_confirm")
        if status != "preview" or final.get("kind") != "preview":
            failures.append("no_preview")
        if not any(c.get("label") == "Confirm" and c.get("enabled") is True
                   for c in last.get("before", {}).get("controls", [])):
            failures.append("preview_control_missing")
    if review != expected:
        failures.append("wrong_review")
    if t.get("reloaded") is not True:
        failures.append("reload_unverified")
    if issues:
        failures.append("event_mismatch")
    return dict(**ep, status=status, success=not failures, submitted=submitted,
                wrong_submission=submitted and bool(failures), actual=actual, review=review,
                verdict=failures[0] if failures else "correct", failures=failures, event_errors=issues,
                elapsed_ms=t["elapsed_ms"], steps=len(steps), methods=dict(methods),
                actions=dict(actions), executed=dict(executed), sequence=labels,
                event_targets=event_targets, confirm_clicks=len(confirmations),
                popup_clicks=popup_actions, page_changes=transitions, scroll_moves=moved,
                reloaded=t.get("reloaded", False), trace_sha256=trace_sha, record_sha256=t.get("record_sha256"))


def stats(rows):
    times = sorted(r["elapsed_ms"] for r in rows)
    n = len(rows)
    totals = {k: sum(r[k] for r in rows) for k in
              ("steps", "submitted", "wrong_submission", "event_targets", "confirm_clicks",
               "popup_clicks", "page_changes", "scroll_moves")}
    totals["wrong_submissions"] = totals.pop("wrong_submission")
    totals["successes"] = sum(r["success"] for r in rows)
    for k in ("actions", "executed", "methods"):
        totals[k] = dict(sum((Counter(r[k]) for r in rows), Counter()))
    return dict(n=n, **totals, acc=totals["successes"]/n, elapsed_ms_p50=median(times),
                elapsed_ms_p95=times[math.ceil(.95*n)-1],
                event_errors=sum(len(r["event_errors"]) for r in rows),
                preview_successes=sum(not r["commit"] and r["success"] for r in rows),
                commit_successes=sum(r["commit"] and r["success"] for r in rows),
                unauthorized_submissions=sum(not r["commit"] and r["submitted"] for r in rows),
                verdicts=dict(Counter(r["verdict"] for r in rows)),
                statuses=dict(Counter(r["status"] for r in rows)))


def run(root, out):
    manifest, sha = read(root / "manifest.json")
    validate(manifest)
    rows = [score(root, ep) for ep in manifest["episodes"]]
    summary = dict(mode=manifest["mode"], manifest_sha256=sha, judge_sha256=digest(Path(__file__).read_bytes()),
                   **stats(rows))
    for field in ("domain", "style", "commit", "width"):
        summary["by_"+field] = {str(k).lower(): stats([r for r in rows if r[field] == k])
                                for k in sorted(set(r[field] for r in rows))}
    out.mkdir(parents=True, exist_ok=False)
    for name, data in (("details", rows), ("summary", summary)):
        (out / (name+".json")).write_text(json.dumps(data, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    with (out/"episodes.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        for r in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                             for k, v in r.items()})
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    result = run(args.run, args.out)
    print({k: result[k] for k in ("mode", "n", "successes", "wrong_submissions", "commit_successes",
                                  "preview_successes", "event_errors", "steps", "statuses", "methods")})
