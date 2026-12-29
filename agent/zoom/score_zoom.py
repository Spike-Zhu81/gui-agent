"""Replay fixed-cost and confidence-based zoom policies on anonymous hit flags."""
import csv
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
CUTOFF = 0.16167622059583664


@dataclass(frozen=True)
class Trial:
    screen: int
    p_min: float | None
    first_hit: int
    zoom_hit: int | None


def read_trials(path):
    trials = []
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != ["screen", "p_min", "first_hit", "zoom_hit"]:
            raise ValueError(f"Invalid header in {path.name}")
        for screen, score, first, zoom in reader:
            if first not in {"0", "1"} or zoom not in {"", "0", "1"}:
                raise ValueError("Expect binary hit flags or a missing second pass")
            if score == "":
                if first != "0" or zoom != "":
                    raise ValueError("Invalid first point cannot hit or trigger zoom")
            elif not 0 < float(score) <= 1:
                raise ValueError("Digit probability out of range")
            trials.append(Trial(int(screen), float(score) if score else None,
                                int(first), int(zoom) if zoom else None))
    if not trials:
        raise ValueError("No trials")
    return trials


def policies(scores):
    """Use first-pass features only. CSV order gives label-independent tie breaks."""
    valid = [i for i, p in enumerate(scores) if p is not None]
    return {
        "first": set(),
        "lowest_25pct": set(sorted(valid, key=scores.__getitem__)[:len(scores) // 4]),
        "fixed": {i for i in valid if scores[i] <= CUTOFF},
        "all_valid": set(valid),
    }


def replay(trials, chosen):
    """An invalid zoom still consumes a call and retains the initial decision."""
    recovered = harmed = hits = 0
    for i, row in enumerate(trials):
        final = row.first_hit
        if i in chosen:
            if row.p_min is None:
                raise ValueError("Zoom selected without a first point")
            if row.zoom_hit is not None:
                final = row.zoom_hit
        recovered += final > row.first_hit
        harmed += final < row.first_hit
        hits += final
    return len(chosen), recovered, harmed, hits


def main():
    dev = read_trials(HERE / "development.csv")
    scores = sorted(r.p_min for r in dev if r.p_min is not None)
    if len(scores) != 64 or (scores[15] + scores[16]) / 2 != CUTOFF:
        raise ValueError("Development calibration does not match the frozen threshold")
    print(f"Frozen cutoff: {CUTOFF}")
    for split, rows in [("development", dev), ("validation", read_trials(HERE / "validation.csv"))]:
        n = len(rows)
        print(f"\n{split}: {n} instructions, {len({r.screen for r in rows})} screenshots")
        print("policy          calls    fixed   harmed    hits     rate")
        for name, selected in policies([r.p_min for r in rows]).items():
            k, fixed, harmed, hits = replay(rows, selected)
            print(f"{name:14} {k:6} {fixed:8} {harmed:8} {hits:7} {hits/n:8.2%}")


if __name__ == "__main__":
    main()
