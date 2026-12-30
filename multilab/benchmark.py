"""Paired comparisons. Finish and freeze every run before creating the larger holdout."""
from __future__ import annotations

from pathlib import Path
from random import Random
import json

from runtime import ROOT, dump, require
from discovery.problems import digest
from .distill import distill
from .session import run, check_case
from .tasks import TASKS, guess, pool

OUT = ROOT / "results" / "multilab"
KINDS = ("knapsack", "schedule", "menu")
POLICIES = ("active", "random")
SEEDS = range(32)
WINDOWS = (2, 4, 8)
DEMO = {"knapsack": "ratio", "schedule": "ratio", "menu": "cheap"}


def holdout(kind, seen):
    rng = Random(32749)
    samples = {}
    while len(samples) < 128:
        n = 7 if kind == "menu" else rng.randint(9, 11)
        x = TASKS[kind].generator(rng, n)
        token = digest(x)
        require(token not in seen, "reused problem")
        samples[token] = x
    keys = list(TASKS[kind].rules)
    rules = keys+["try:"+r for r in keys]
    failures = dict.fromkeys(rules, 0)
    for x in samples.values():
        answer = check_case(kind, x)["value"]
        for name in rules:
            failures[name] += int(guess(kind, x, name)["value"] != answer)
    return dict(count=len(samples), digest=digest(list(samples)), failures=failures)


def stats(report):
    """Distinguish elimination of original policies from all failed extensions."""
    history = report["history"]
    rows = {}
    for k in WINDOWS:
        block = history[:k]
        direct = block[-1]["update"]["direct_left"]
        n = len(TASKS[report["settings"]["kind"]].rules)
        failed = 2*(n-direct) - (block[-1]["update"]["after"]-direct)
        rows[str(k)] = dict(direct=n-direct, total=failed)
    return dict(digest=report["digest"], pool=report["cases_digest"],
                survivors=report["result"]["survivors"],
                used=len(history), windows=rows,
                dominated=sum(e["question"]["reason"] == "dominated" for e in history))


def benchmark():
    pairs, seen = [], set()
    for kind in KINDS:
        for seed in SEEDS:
            cases = pool(kind, seed, 64)
            seen.update(map(digest, cases))
            row = dict(kind=kind, seed=seed)
            for policy in POLICIES:
                trial = run(kind=kind, seed=seed, policy=policy, count=64, budget=8)
                require(trial["cases_digest"] == digest(cases), "unpaired experiment")
                row[policy] = stats(trial)
            pairs.append(row)
    frozen = digest(pairs)
    external = {kind: holdout(kind, seen) for kind in KINDS}
    summary = {}
    for kind in KINDS:
        group = [r for r in pairs if r["kind"] == kind]
        summary[kind] = {}
        for key in POLICIES:
            runs = [r[key] for r in group]
            fails = external[kind]["failures"]
            summary[kind][key] = {
                "runs": len(runs), "queries": sum(a["used"] for a in runs),
                "dominance_questions": sum(a["dominated"] for a in runs),
                "empty": sum(not a["survivors"] for a in runs),
                "has_heldout_failure": sum(any(fails[g] for g in a["survivors"]) for a in runs),
                "all_survivors_pass": sum(bool(a["survivors"]) and
                                           all(fails[g] == 0 for g in a["survivors"]) for a in runs),
                "rejections": {str(k): {m: sum(a["windows"][str(k)][m] for a in runs)
                                       for m in ("direct", "total")} for k in WINDOWS}}
        delta = [r["active"]["windows"]["2"]["direct"] -
                 r["random"]["windows"]["2"]["direct"] for r in group]
        summary[kind]["direct_at_2"] = dict(wins=sum(d > 0 for d in delta),
                                            ties=delta.count(0), losses=sum(d < 0 for d in delta))
    require(frozen == digest(pairs), "changed after grading")
    return dict(format="finite-benchmark-1", seeds=list(SEEDS), policies=list(POLICIES),
                count=64, budget=8, holdout_seed=32749, frozen=frozen, summary=summary,
                holdout=external, pairs=pairs)


def build():
    for kind in TASKS:
        report = run(kind=kind)
        yield kind, report
        if kind in DEMO:
            yield kind+"_witness", distill(report, 1, DEMO[kind])
    yield "benchmark", benchmark()


def verify():
    for name, record in build():
        prior = json.loads((OUT / (name+".json")).read_text(encoding="utf8"))
        require(digest(prior) == digest(record), "reproduction failed for "+name)
        print("Recomputed", name, flush=True)
    print("96 matched pairs, 192 runs, 384 larger holdout instances verified.")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--build"]:
        for name, result in build():
            dump(OUT/(name+".json"), result)
            print(name, digest(result), flush=True)
    elif not sys.argv[1:]:
        verify()
    else:
        raise SystemExit("python -m multilab.benchmark [--build]")
