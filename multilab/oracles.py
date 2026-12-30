"""Independent small-instance labels. No optimization routine or greedy rule is imported."""
from itertools import combinations, product


def enumerate_answer(kind, x):
    if kind == "thermal":
        from discovery.environment import measure
        from discovery.problems import Trial
        return measure(Trial.load(x), "both")
    if kind == "menu":
        return min((max(t[1] for t in choice) for choice in product(*x["options"])
                    if sum(t[0] for t in choice) <= x["budget"]), default=None)
    rows = x["items" if kind == "knapsack" else "jobs"]
    best = 0
    for size in range(1, len(rows)+1):
        for subset in combinations(rows, size):
            if kind == "knapsack":
                feasible = sum(item[0] for item in subset) <= x["capacity"]
            elif kind == "schedule":
                feasible = all(a[1] <= b[0] or b[1] <= a[0] for a, b in combinations(subset, 2))
            else:
                raise ValueError("unknown label source")
            if feasible:
                best = max(best, sum(t[-1] for t in subset))
    return best
