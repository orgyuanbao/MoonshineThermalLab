"""Check the paper's fixed-boundary corollary, nine-cell construction and paired alarm changes.

Run from any directory with Python 3.12. The plot uses the original test batch at
n=48. Use --print-points to recover the data block between the markers in paper.tex.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from fractions import Fraction as F
from itertools import product
import json
import math
from pathlib import Path

from verify_math import assemble, solve, matvec, norm, require

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"
W, S = F(1, 5), F(5)
BEGIN, END = "% BEGIN PAIRED POINTS", "% END PAIRED POINTS"


def fixed_boundary_tests():
    """Check individual row signs and both orientations of the attaining vector."""
    checks = 0
    for n in (2, 3, 4):
        weak = assemble(n, [W] * 4)
        for h in [(W,) * 4, (F(1),) * 4, (S,) * 4, (W, S, F(1), F(3, 2)), (W, S, W, S)]:
            A = assemble(n, h)
            # Solve A H = A_w one column at a time.
            H = list(zip(*(solve(A, col) for col in zip(*weak))))
            for p, q in product(map(F, (0, 2, 10)), repeat=2):
                big, small = max(p, q), min(p, q)
                rows = []
                for i, row in enumerate(H):
                    off = [v for j, v in enumerate(row) if i != j]
                    a, b = row[i], sum(abs(v) for v in off)
                    require(a > b and max(off) <= 0, "Incorrect sign or dominance")
                    rows.append(a * big + b * small)
                target = rows.index(max(rows))
                v = ([-q] if p >= q else [p]) * (n * n)
                v[target] = p if p >= q else -q
                e = solve(A, matvec(weak, v))
                require((max(F(0), max(v)), max(F(0), -min(v))) == (p, q), "Peaks")
                require(norm(e) == abs(e[target]) == max(rows), "Fixed-boundary maximizer")
                require(norm(e) <= big + F(48 * n, 50 * n + 5) * small, "Uniform bound")
                if n == 2:
                    sharp_four = big + F(2352, 3131) * small
                    require(norm(e) <= sharp_four, "Sharp four-cell bound")
                    if h == (W, S, W, S):
                        require(norm(e) == sharp_four, "Four-cell sharpness at the weak corner")
                    # Endpoints suffice for each linear functional on the box.
                    actual = max(norm(matvec(H, x)) for x in product((p, -q), repeat=4)
                                 if max(F(0), max(x)) == p and max(F(0), -min(x)) == q)
                    require(actual == max(rows), "Four-cell exhaustive peak comparison")
                checks += 1
    return checks


def nine_cell():
    weak = assemble(3, [W] * 4)
    values = []
    for p, q, h, expected in [
        (1, 1, S, F(299, 155)), (10, 10, S, F(2990, 155)),
        (10, 2, S, F(1838, 155)), (10, 2, W, F(10)), (10, 2, F(1), F(358, 31)),
    ]:
        v = [-F(q)] * 9
        v[4] = F(p)
        r = matvec(weak, v)
        e = solve(assemble(3, [h] * 4), r)
        require(e[4] == norm(e) == expected, "Nine-cell maximum")
        if h == S:
            require(all(t == -F(11 * q, 155) for i, t in enumerate(e) if i != 4), "Outer cells")
        if (p, q) == (10, 2):
            require(r == [F(-8, 31), F(-376, 31), F(-8, 31),
                          F(-376, 31), F(48), F(-376, 31),
                          F(-8, 31), F(-376, 31), F(-8, 31)], "Nine-cell residual")
        values.append(str(e[4]))
    return values


def source_rows():
    for filename in ("peak_fixed.csv", "peak_extra.csv"):
        with (OUT / filename).open(encoding="utf-8", newline="") as stream:
            yield from csv.DictReader(stream)


def paired_results():
    """Pair identical parameters across grids, retaining the original trial index."""
    spec = json.loads((ROOT / "peak_protocol.json").read_text(encoding="utf-8"))
    tau = spec["threshold"]
    require(spec["n"] == [24, 48, 96] and tau == .001 and spec["count"] == 256, "Experiment design")
    grids = tuple(spec["n"])
    changes, plots, seen = defaultdict(list), [], set()
    by_key, input_keys = {}, {}
    selected = Counter()
    exceedances = 0
    for row in source_rows():
        stream, n, index = row["stream"], int(row["n"]), int(row["index"])
        tag = (stream, index)
        require((tag, n) not in seen, "Duplicate prediction")
        seen.add((tag, n))
        params = tuple(float(row[k]) for k in ("left", "right", "bottom", "top"))
        require(by_key.setdefault(tag, params) == params, "Parameters differ across grids")
        require(input_keys.setdefault((stream, params), index) == index, "Repeated parameter vector")
        p, q = float(row["pos"]), float(row["neg"])
        big, small = max(p, q), min(p, q)
        c = 48 * n / (50 * n + 5)
        one, two, err = (float(row[k]) for k in ("sharp_factor", "two_peak", "error"))
        require(small >= 0 and 0 <= err <= two + 1e-11, "Peak sign or two-peak bound")
        require(math.isclose(one, (1 + c) * big, abs_tol=1e-14, rel_tol=1e-12) and
                math.isclose(two, big + c * small, abs_tol=1e-14, rel_tol=1e-12) and
                abs(one - two - c * abs(p - q)) < 1e-14, "Gain identity")
        require(not (one <= tau < two), "Reversed decision")
        changed = two <= tau < one
        if changed:
            require(err <= tau, "Missed exceedance")
            changes[stream].append((index, n))
        if stream == "holdout" and n == 48:
            group = "keep" if one <= tau else "flip" if changed else "alarm"
            selected[group] += 1
            exceedances += int(err > tau)
            if index in (27, 37):
                observed = tuple(f"{x / tau:.4f}" for x in (one, two, float(row["boundary_range"]), err, one - two))
                expected = {27: ("1.5098", "1.0050", "0.9369", "0.6502", "0.5048"),
                            37: ("1.2366", "0.8438", "0.7567", "0.5763", "0.3928")}
                require(observed == expected[index], "Values and differences in Figure 4")
            plots.append((index, group, big / tau, small / tau))
    report = {}
    expected = {"original": ([25, 27, 29], [213, 16, 16, 11]),
                "holdout": ([22, 28, 29], [218, 10, 15, 13]),
                "extension": ([23, 23, 25], [220, 13, 11, 12])}
    require(seen == {((stream, i), n) for stream in expected for i in range(256) for n in grids},
            "Coverage across grids")
    for stream in expected:
        pairs = changes[stream]
        by_id = Counter(i for i, _ in pairs)
        by_grid = Counter(n for _, n in pairs)
        freq = [sum(by_id[i] == k for i in range(256)) for k in range(4)]
        counts = [by_grid[n] for n in grids]
        require((counts, freq) == expected[stream], "Paired decisions")
        require(sum(k * f for k, f in enumerate(freq)) == len(pairs), "Multiplicity")
        report[stream] = dict(changes_per_grid=counts, conditions_by_count=freq,
                              changed_predictions=len(pairs), changed_conditions=len(by_id))
    require(selected == {"keep": 203, "flip": 28, "alarm": 25}, "Decision plot classes")
    require(exceedances == 2, "Exceedances in Figure 4")
    records = sorted(plots)
    require(records[37][1] == "flip" and records[27][1] == "alarm", "Highlighted examples")
    return report, records


def coordinates(plots):
    """The two marked points keep their index so annotations follow the data."""
    names = {"keep": "keptpoint", "flip": "changedpoint", "alarm": "alarmpoint"}
    lines = [BEGIN]
    for i, group, x, y in plots:
        require(0 <= y <= x <= 1.5 and y <= .65, "Point outside plot")
        lines.append(f"\\{names[group]}{{{x:.7f}}}{{{y:.7f}}}% {i + 1}")
        if i in (27, 37):
            label = "exampleA" if i == 37 else "exampleB"
            lines.append(f"\\coordinate ({label}) at ({x:.7f},{y:.7f});")
    return "\n".join(lines + [END])


def validate():
    report, plots = paired_results()
    source = (ROOT / "paper/paper.tex").read_text(encoding="utf-8")
    require(source.count(BEGIN) == source.count(END) == 1 and coordinates(plots) in source,
            "Figure coordinates differ from raw data")
    return {"batches": report, "nine_cell": nine_cell(), "fixed_boundary_checks": fixed_boundary_tests()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--print-points", action="store_true", help="write the TikZ point block to stdout")
    args = cli.parse_args()
    print(coordinates(paired_results()[1]) if args.print_points else json.dumps(validate(), indent=2))
