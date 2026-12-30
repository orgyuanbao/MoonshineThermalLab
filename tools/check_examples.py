"""Run the README commands, independently verify the field, and check the two cases."""
from __future__ import annotations

import csv
from fractions import Fraction
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(*argv):
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", *argv],
                            cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf8")
    return result.stdout


def cli(*argv):
    return json.loads(run("thermal_agent.py", *argv, "--json"))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def check_opening_example(tmp):
    """Reproduce the 48x48 case on slides 2 and 6, including both error measures."""
    with (ROOT / "results/historical.csv").open(encoding="utf8", newline="") as stream:
        rows = [r for r in csv.DictReader(stream)
                if (r["stream"], r["n"], r["index"]) == ("original", "48", "122")]
    require(len(rows) == 1, "Expected exactly one classroom case")
    h = [rows[0][side] for side in ("left", "right", "bottom", "top")]
    proof = tmp / "classroom.json.gz"
    result = cli("check", "--n", "48", "--h", *h, "--tau", "0.001",
                 "--repair", "--locate", "--proof", proof)
    run("-I", "-S", "verify_proof.py", proof)
    with gzip.open(proof, "rt", encoding="utf8") as stream:
        cert = json.load(stream)
    action = cert["repair"]
    n, scale = cert["n"], cert["scale"]
    require(n == 48 and result["status"] == "exceed", "Opening grid")
    require(action["state"] == "minimum" and action["forced"] == action["possible"] == 38
            and len(action["edits"]) == 38, "Opening example requires exactly 38 changes")
    require(action["upper"] * 10**9 <= 999948 * scale, "Opening example after repair")
    require(cert["location"]["unique"] and cert["location"]["x"] == cert["location"]["y"] == n,
            "The maximum pointwise error should be in the top-right corner")

    # The largest temperatures in two fields may occur in different cells.
    # Bound each field's maximum before subtracting. This differs from max |T-P|.
    w = cert["witnesses"][-1]
    lower_shift, upper_shift = w["shifts"]
    a, b = w["curvatures"]
    phi = [i*(n-1-i) + j*(n-1-j) for i in range(n) for j in range(n)]
    terms = list(zip(w["candidate"], phi, strict=True))
    lower = max(v + lower_shift - a*f for v, f in terms)
    upper = max(v + upper_shift + b*f for v, f in terms)
    peak = Fraction(max(cert["prediction"]))
    lo = Fraction(lower, scale) - peak
    hi = Fraction(upper, scale) - peak
    require(Fraction(1465, 10**7) < lo <= hi < Fraction(1475, 10**7),
            "Peak temperature difference disagrees with the slides")
    print(f"48x48: peak difference {float(lo):.6f}, 38 necessary changes, "
          f"verified error <= {action['upper']/scale:.9f} after correction.")


def main():
    for n, rho, h in [(2, "1", "1/5"), (3, "1", "5/13"), (4, "1/2", "5/17")]:
        result = cli("search", "--n", str(n), "--rho", rho)
        require(result["reference_h"] == h, "Reference search")
    passed = cli("check", "--case", "accept")
    require(passed["status"] == "accept" and passed["pcg"] == 2
            and passed["hi"] * 1000 < passed["scale"], "Sample 518")
    with tempfile.TemporaryDirectory() as tmp:
        check_opening_example(Path(tmp))
        proof = Path(tmp) / "case.json.gz"
        field = Path(tmp) / "field.csv"
        bad = cli("check", "--case", "exceed", "--repair", "--locate",
                  "--proof", proof, "--field", field)
        pos, decision = bad["location"], bad["repair"]
        require(bad["status"] == "exceed" and bad["pcg"] == 4 and bad["checks"] == 1,
                "Sample 331 trajectory")
        require(pos["unique"] and (pos["x"], pos["y"]) == (24, 24), "Peak location")
        require(decision["state"] == "minimum" and decision["forced"] == 1
                and len(decision["edits"]) == 1, "One necessary change")
        # -I -S disables site packages and PYTHONPATH for the independent verifier.
        run("-I", "-S", "verify_proof.py", proof)
        with gzip.open(proof, "rt", encoding="utf8") as stream:
            data = json.load(stream)
        need = list(data["prediction"])
        for k, v in data["repair"]["edits"]:
            need[k] = v / data["scale"]
        with field.open(encoding="utf8", newline="") as stream:
            rows = [list(map(float, line)) for line in csv.reader(stream)]
        require(len(rows) == 24 and all(len(row) == 24 for row in rows), "Field shape")
        require([v for row in rows for v in row] == need, "Field disagrees with proof")
        require(data["repair"]["upper"] * 1_000_000 < 785 * data["scale"], "Repaired bound")
    print("3 reference searches, cases 518/331, 576 exported cells and isolated verifier passed")


if __name__ == "__main__":
    main()
