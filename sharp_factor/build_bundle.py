"""Assemble a standalone course archive from the verified source and frozen inputs."""
from __future__ import annotations
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
from hashlib import sha256
from argparse import ArgumentParser
from resources import BASE,resolve_input
from reproduce import verify_files


def build(output):
    manifest = BASE / "SHA256SUMS"
    count = verify_files()
    rows = [entry.split("  ",1) for entry in manifest.read_text(encoding="utf-8").splitlines()]
    rows.append([sha256(manifest.read_bytes()).hexdigest(), "SHA256SUMS"])
    if len(rows)!=count+1:
        raise ValueError("Manifest count mismatch")
    blobs=[]
    for expected, name in rows:
        raw=resolve_input(name).read_bytes()
        if sha256(raw).hexdigest()!=expected:
            raise ValueError("Input changed during packaging: "+name)
        blobs.append((name,raw))
    output.parent.mkdir(exist_ok=True,parents=True)
    with ZipFile(output,"x",compression=ZIP_DEFLATED,compresslevel=8) as z:
        for name,raw in sorted(blobs):
            info=ZipInfo(name,date_time=(2026,12,13,0,0,0))
            info.create_system=3
            info.external_attr=0o100644<<16
            z.writestr(info,raw,compress_type=ZIP_DEFLATED,compresslevel=8)
    with ZipFile(output) as z:
        if z.testzip() or any(z.read(k)!=b for k,b in blobs):
            raise IOError("Archive verification failed")
    print("Created",output,"with",len(blobs),"verified files.")


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path,help="a new ZIP path")
    build(parser.parse_args().output.resolve())
