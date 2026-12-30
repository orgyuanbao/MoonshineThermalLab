"""Public, unlabeled design space. The same designs are used in all four worlds."""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import json
from random import Random


def digest(value):
    wire = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return sha256(wire.encode("utf8")).hexdigest()


@dataclass(frozen=True)
class Trial:
    # Each cell describes a possible error T-P and a displayed price.
    cells: tuple[tuple[int, int, int], ...]
    q: int
    budget: int

    def __post_init__(self):
        if type(self.cells) is not tuple or not 1 <= len(self.cells) <= 10:
            raise ValueError("1 to 10 cells required")
        if type(self.q) is not int or not 1 <= self.q <= 100:
            raise ValueError("invalid step")
        if type(self.budget) is not int or not 0 <= self.budget <= 1000:
            raise ValueError("invalid budget")
        for cell in self.cells:
            if type(cell) is not tuple or len(cell) != 3 or any(type(t) is not int for t in cell):
                raise ValueError("expected integer l,u,cost")
            l, u, cost = cell
            if not -100 <= l <= u <= 100 or not 1 <= cost <= 100:
                raise ValueError("invalid interval or cost")

    def record(self):
        return dict(cells=[list(c) for c in self.cells], q=self.q, budget=self.budget)

    @classmethod
    def load(cls, value):
        if set(value) != {"cells", "q", "budget"}:
            raise ValueError("unexpected trial fields")
        return cls(tuple(tuple(c) for c in value["cells"]), value["q"], value["budget"])


def designs(seed, count, *, large=False):
    if type(seed) is not int or not 0 <= seed < (1 << 48) or not 1 <= count <= 4096:
        raise ValueError("invalid design parameters")
    rng = Random(seed)
    result = {}
    while len(result) < count:
        n = rng.randint(5, 8) if large else rng.randint(1, 4)
        scale = 30 if large else 9
        cells = []
        for _ in range(n):
            l = rng.randint(-scale, scale)
            u = min(scale, l + rng.randint(0, scale))
            cells.append((l, u, rng.randint(1, 9 if large else 4)))
        q = rng.randint(1, 18 if large else 7)
        budget = rng.randint(0, n if rng.random() < 0.45 else sum(c[2] for c in cells))
        result[Trial(tuple(cells), q, budget)] = None
    return list(result)


def amount(twice):
    if type(twice) is not int or twice < 0:
        raise ValueError("expected nonnegative doubled value")
    return str(twice // 2) + (".5" if twice % 2 else "")
