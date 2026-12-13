"""Rebuild or verify the root SHA256SUMS.txt from staged Git blobs only."""
from hashlib import sha256
from pathlib import Path
from argparse import ArgumentParser
from subprocess import run

MANIFEST = "SHA256SUMS.txt"


def indexed_hashes(root):
    def git(*args, data=None):
        return run(["git", *args], cwd=root, input=data, capture_output=True, check=True).stdout

    blobs = {}
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        metadata, name = record.split(b"\t", 1)
        mode, oid, stage = metadata.split()
        if mode not in (b"100644", b"100755") or stage != b"0":
            raise ValueError("Expected regular tracked files and a resolved index")
        path = name.decode("utf-8")
        if any(c in path for c in "\r\n\t\\:"):
            raise ValueError("Non-portable filename in index")
        if path != MANIFEST:
            blobs[path] = oid
    if not blobs or "README.md" not in blobs:
        raise ValueError("Empty or incomplete index")
    names = sorted(blobs)
    payload = git("cat-file", "--batch", data=b"".join(blobs[n] + b"\n" for n in names))
    result = []
    offset = 0
    for name in names:
        end = payload.index(b"\n", offset)
        actual, kind, size = payload[offset:end].split()
        start, offset = end + 1, end + 2 + int(size)
        if actual != blobs[name] or kind != b"blob" or payload[offset - 1:offset] != b"\n":
            raise ValueError("Unexpected Git object or length")
        result.append(sha256(payload[start:offset - 1]).hexdigest() + "  " + name + "\n")
    if offset != len(payload):
        raise ValueError("Unexpected trailing content")
    return "".join(result).encode("utf-8")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write the manifest from the staged index")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    user_file = root / MANIFEST
    expected = indexed_hashes(root)
    if args.write:
        user_file.write_bytes(expected)
        print("Rebuilt SHA256SUMS.txt from the Git index. Stage the manifest separately.")
    elif expected != user_file.read_bytes():
        raise SystemExit("SHA256SUMS.txt is out of sync with the index")
    else:
        print("All staged files are listed exactly once.")
