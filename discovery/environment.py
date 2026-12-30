"""Experiment apparatus only. No learned expression, rank rule or midpoint formula is used."""
from __future__ import annotations
from itertools import product
from .problems import Trial

WORLDS = {
    "free": (False, False),
    "priced": (False, True),
    "step": (True, False),
    "both": (True, True),
}


def menu(cell, q, stepped):
    # Twice the shift. On integer intervals a continuous minimizer occurs on
    # the half grid (intersection of lines with slopes +1 and -1).
    # Beyond twice the largest endpoint magnitude, zero is at least as good.
    l, u, _ = cell
    stride = 2 * q if stepped else 1
    limit = 4 * max(abs(l), abs(u)) // stride
    return range(-limit * stride, limit * stride + 1, stride)


def measure(trial: Trial, world: str):
    """Exact doubled loss by enumerating offsets and affordable support masks."""
    stepped, priced = WORLDS[world]
    rows = []
    for cell in trial.cells:
        l, u, w = cell
        changed = min(max(abs(2*l - k), abs(2*u - k)) for k in menu(cell, trial.q, stepped))
        rows.append((w if priced else 1, max(abs(2*l), abs(2*u)), changed))
    best = max(t[1] for t in rows)
    # Paying for permission to use offset zero cannot improve an optimum.
    for mask in range(1, 1 << len(rows)):
        expense = peak = 0
        for j, (price, same, edited) in enumerate(rows):
            if mask & (1 << j):
                expense += price
                peak = max(peak, edited)
            else:
                peak = max(peak, same)
            if expense > trial.budget or peak >= best:
                break
        else:
            best = peak
    return best


def cartesian(trial: Trial, world: str):
    """Second, tiny-domain oracle. Enumerate the actual edit vectors directly."""
    stepped, priced = WORLDS[world]
    if len(trial.cells) > 3 or max(abs(a) for c in trial.cells for a in c[:2]) > 5:
        raise ValueError("Cartesian cross-check is for tiny experiments only")
    best = 10**6
    for offsets in product(*(menu(c, trial.q, stepped) for c in trial.cells)):
        cost = sum((c[2] if priced else 1) for c, k in zip(trial.cells, offsets) if k)
        if cost <= trial.budget:
            worst = max(abs(2*v-k) for c,k in zip(trial.cells, offsets) for v in c[:2])
            best = min(best, worst)
    return best
