"""Resolve versioned dependencies without keeping a second copy of Moonshine in Git."""
from pathlib import Path, PurePosixPath
import sys

BASE = Path(__file__).resolve().parent
STANDALONE = (BASE / "core" / "source_manifest.json").is_file()
CORE = (BASE / "core") if STANDALONE else (BASE.parent / "MoonshineThermalLab")
KERNELS = CORE if STANDALONE else CORE / "thermal/home/projects/thermal-rom/workspace/experiments"


def resolve_input(name):
    """Map the standalone bundle manifest to the shared files in a full checkout."""
    rel = PurePosixPath(name)
    if not rel.parts or rel.is_absolute() or ".." in rel.parts or "\\" in name or ":" in name:
        raise ValueError("Invalid resource path")
    if rel.parts[0] != "core":
        return BASE / rel
    if rel.as_posix() in {"core/stage4_kernels_v1.py", "core/thermal_solver.py"}:
        return KERNELS / rel.name
    return CORE.joinpath(*rel.parts[1:])


def register_runtime():
    if not (CORE / "source_manifest.json").is_file():
        raise FileNotFoundError("Clone the full repository or extract the complete standalone ZIP.")
    for folder in dict.fromkeys((KERNELS, CORE)):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
