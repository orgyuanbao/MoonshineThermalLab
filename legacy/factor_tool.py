"""Moonshine tool for testing an amplification factor by exact induced row norms."""
from __future__ import annotations

from fractions import Fraction as F
from functools import lru_cache
from itertools import product
from pathlib import Path
import re

from resources import BASE, register_runtime
register_runtime()
from residual_study.exact_audit import apply, inverse_grid

WEAK = F(1, 5)
STRONG = F(5)
NAME = "check_operator_factor"
SCHEMA = {
    "type": "object", "required": ["n", "scale", "levels"], "additionalProperties": False,
    "properties": {
        "n": {"type": "integer", "minimum": 1, "maximum": 4,
              "description": "n by n cells, n=1,2,3 or 4."},
        "levels": {"type": "string", "enum": ["ends", "three"],
                   "description": "ends uses 1/5 and 5, three also includes h=1 on each side."},
        "scale": {"type": "string", "pattern": "^[1-9][0-9]{0,6}(/[1-9][0-9]{0,6})?$",
                  "description": "Positive rational factor, e.g. 1 or 3/2, at most 10."},
    }
}


def beta(n, h):
    return (2 * h) / (2 * n + h)


def boundary_diagonal(n, h):
    left, right, bottom, top = (beta(n, x) for x in h)
    return [left * (x == 0) + right * (x == n - 1)
            + bottom * (y == 0) + top * (y == n - 1)
            for y in range(n) for x in range(n)]


def weak_action(n, v):
    d = boundary_diagonal(n, (WEAK,) * 4)
    r = []
    for i, entry in enumerate(v):
        y, x = divmod(i, n)
        flux = sum(entry - v[b*n + a] for a, b in
                   ((x-1, y), (x+1, y), (x, y-1), (x, y+1)) if 0 <= a < n and 0 <= b < n)
        r.append(d[i] * entry + flux)
    return r


def levels_for(levels):
    return {"ends": (WEAK, STRONG), "three": (WEAK, F(1), STRONG)}[levels]


@lru_cache(maxsize=8)
def sweep(n, levels):
    """Take the exact operator norm, not a sample over a few residuals."""
    weak_diag = boundary_diagonal(n, (WEAK,)*4)
    best = F(-1)
    count = 0
    for h in product(levels_for(levels), repeat=4):
        green = inverse_grid(n, h)
        diag_delta = [d-w for d, w in zip(boundary_diagonal(n, h), weak_diag)]
        for i, row in enumerate(green):
            coefficients = [F(i == j) - g * delta for j, (g, delta) in enumerate(zip(row, diag_delta))]
            row_norm = sum(abs(v) for v in coefficients)
            if row_norm > best:
                best = row_norm
                v = [1 if entry > 0 else -1 for entry in coefficients]
                r = weak_action(n, v)
                e = apply(green, r)
                if e[i] != best:
                    raise ArithmeticError("The sign-vector witness failed its independent equation check")
                witness = {"boundaries": list(map(str, h)), "target_zero_based": i,
                           "weak_solution": v, "residual": list(map(str, r)),
                           "error": list(map(str, e)), "true_error_inf": str(best)}
        count += 1
    if max(map(abs, map(F, witness["error"]))) != best:
        raise ArithmeticError("The recorded row does not attain the exact operator norm")
    return count, best, witness


def evaluate(runtime, *, n, levels, scale):
    if not isinstance(scale, str) or not re.fullmatch(SCHEMA["properties"]["scale"]["pattern"], scale):
        raise ValueError("Invalid scale")
    if type(n) is not int or n not in range(1, 5) or levels not in {"ends","three"} or F(scale) > 10:
        raise ValueError("Invalid grid, parameter levels or scale")
    count, best, maximizer = sweep(n, levels)
    fails = best > F(scale)
    return {
        "candidate": "weak_solution_factor", "grid": [n, n], "partition": "all_cells",
        "residual_values": None, "input_scope": "all real residual vectors by the induced infinity norm",
        "scale": str(F(scale)), "arithmetic": "fractions.Fraction",
        "boundary_order": ["left", "right", "bottom", "top"],
        "boundary_levels": list(map(str, levels_for(levels))), "checked_cases": count,
        "total_cases": len(levels_for(levels))**4, "operator_rows": count*n*n,
        "status": "counterexample" if fails else "no_counterexample_in_domain",
        "max_ratio_on_grid": str(best), "maximizer": maximizer,
        "witness": {**maximizer, "candidate_bound": str(F(scale)),
                    "violation_margin": str(best-F(scale))} if fails else None,
    }


def make_manager(home):
    import run_moonshine
    run_moonshine.bootstrap_runtime()
    from moonshine.moonshine_constants import MoonshinePaths
    from moonshine.tools.manager import ToolManager
    from moonshine.tools.registry import ToolDefinition
    manager = ToolManager(MoonshinePaths(Path(home)))
    manager.registry.register(ToolDefinition(
        name=NAME, description="Compute max ||A(h)^-1 A_weak||_infinity over the selected boundary grid "
        "by exact row sums and produce a sign-vector witness. For this finite set of boundary tuples, "
        "all real residuals are covered. No conclusion about unsampled boundary coefficients.",
        parameters=SCHEMA, handler=evaluate, handler_name="factor_tool.evaluate",
        source="project", source_path=str(Path(__file__).resolve()),
        body="Choose n and a rational multiplier. Compare the exact worst ratio and the proposed multiplier.",
    ))
    return manager
