"""Validate a lean runtime distribution without modifying either experimental lock."""
from hashlib import sha256
import json

from runtime import ROOT, ARCHIVE, require

RECORD = ROOT / "results/publication.json"
RECORD_SHA = "07c56f3043cd93022f673d4f086a7dddf5d8226080b52234b08086f43482c787"


# The public history was rewritten. Only source revision identifiers changed
# in protocol.json and in the provenance file covered by legacy/SHA256SUMS.
# Each pair pins the original design digest and the exact public copy.
REVISION_DIGESTS = {
    "legacy/SHA256SUMS": (
        "382d612232a6f77f958908b319da89db95dd4070dfa07c298ab4f70dcaa05cd2",
        "3f573b30acc46b4937c003dd73ce5a5658d08cce8a225dadcbbc10585d78155c",
    ),
    "protocol.json": (
        "d383477e9b94ce438dcfd110f7fc4400e8413c17c6624dc4fd4885ebc8e4ac5c",
        "79a1eb8a5c816846017be186a8bdcfa2a8dd74a5222d1cd4020da45ccc079fb3",
    ),
}


def public_design_files(frozen):
    """Check the original pins before resolving the two public references."""
    public = dict(frozen)
    for name, (original, current) in REVISION_DIGESTS.items():
        require(frozen.get(name) == original, "Unexpected sealed metadata: " + name)
        public[name] = current
    return public


def _sha(path):
    return sha256(path.read_bytes()).hexdigest()


def _record():
    raw = RECORD.read_bytes()
    require(sha256(raw).hexdigest() == RECORD_SHA, "Publication record changed")
    return json.loads(raw)


def validate_dependencies():
    """All retained files must match the pinned public inventory."""
    record = _record()
    lock = ROOT / "results/design_lock.json"
    require(_sha(lock) == record["design_lock_sha256"], "Design lock changed")
    inventory = ARCHIVE / "SHA256SUMS"
    pinned = public_design_files(json.loads(lock.read_bytes())["files"])
    require(_sha(inventory) == pinned["legacy/SHA256SUMS"], "Public inventory changed")
    rows = inventory.read_text(encoding="utf8").splitlines()
    hashes = {name: val for val, name in (line.split("  ", 1) for line in rows)}
    require(len(hashes) == len(rows) == record["baseline_original_count"], "Bad baseline inventory")
    retained = set(record["retained_names"])
    retained.update(name for name in hashes if name.startswith(record["retained_subtree"]))
    require(len(retained) == record["baseline_retained_count"] and retained <= hashes.keys(),
            "Incomplete dependency selection")
    for name in sorted(retained):
        path = (ARCHIVE / name).resolve()
        require(path.is_relative_to(ARCHIVE) and path.is_file() and _sha(path) == hashes[name],
                "Baseline changed: " + name)


def sealed_experiment_digest():
    """Reverse the reference and distribution edits and check both recorded digests."""
    record = _record()
    data = (ROOT / "experiment.py").read_bytes()
    require(sha256(data).hexdigest() ==
            "ba2df3c2a872c7ac336b8b86e4da0328fb4fb69e5925c7685276e0bf08b73de8",
            "Public experiment changed")
    # Restore the first published copy before checking the original source.
    data = data.replace(b'from publication import validate_dependencies, sealed_experiment_digest, public_design_files',
                        b'from publication import validate_dependencies, sealed_experiment_digest')
    data = data.replace(b'require(public_design_files(old["files"])==current and',
                        b'require(old["files"]==current and')
    require(sha256(data).hexdigest() == record["experiment_published_sha256"],
            "Published experiment changed")
    changes = (
        (b'from publication import validate_dependencies, sealed_experiment_digest\n\n\n',
         record["original_validation"].encode("utf8")),
        (b'    current["experiment.py"]=sealed_experiment_digest()\n', b''),
    )
    for replacement, original in changes:
        require(data.count(replacement) == 1, "Ambiguous publication patch")
        data = data.replace(replacement, original)
    sealed = sha256(data).hexdigest()
    require(sealed == record["experiment_frozen_sha256"], "Cannot recover frozen experiment")
    return sealed
