#!/usr/bin/env python3
"""Generate SXMP compact binary mod-patch asset for Sonic Origins (single-program).

Reads raw ExeFS NSOs (from porter's extract/<ver>/exefs) and the rewritten
Android patched_<ver> directory, diffs the decompressed NSO images against
<mod>.patched.bin, bundles companion TSV metadata, and compresses with zstd.
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

try:
    import compression.zstd as zstd_mod
except ImportError:
    from backports import zstd as zstd_mod
import lz4.block

MODULES = ("main", "subsdk0", "sdk")
AUX_EXTS = (".fixups.tsv", ".gates.tsv", ".sites.tsv", ".cuts.tsv", ".obs.tsv")
MAGIC = b"SXMP"
VERSION = 1


def load_nso_image(nso_bytes: bytes, out_size: int | None = None) -> tuple[bytes, bytearray]:
    if len(nso_bytes) < 0x100 or nso_bytes[:4] != b"NSO0":
        raise ValueError("Invalid NSO0 header")
    flags = struct.unpack_from("<I", nso_bytes, 0x0C)[0]
    build_id = nso_bytes[0x40:0x50]
    segs = []
    max_end = 0
    for i in range(3):
        file_off, mem_off, dec_sz = struct.unpack_from("<III", nso_bytes, 0x10 + i * 0x10)
        comp_sz = struct.unpack_from("<I", nso_bytes, 0x60 + i * 4)[0]
        segs.append((file_off, mem_off, dec_sz, comp_sz, bool((flags >> i) & 1)))
        max_end = max(max_end, mem_off + dec_sz)
    size = max(max_end, out_size or 0)
    img = bytearray(size)
    for file_off, mem_off, dec_sz, comp_sz, is_comp in segs:
        chunk = nso_bytes[file_off : file_off + comp_sz]
        if is_comp:
            chunk = lz4.block.decompress(chunk, uncompressed_size=dec_sz)
        img[mem_off : mem_off + dec_sz] = chunk
    return build_id, img


def diff_runs(base: bytes, patched: bytes) -> list[tuple[int, bytes]]:
    n = min(len(base), len(patched))
    runs: list[tuple[int, bytes]] = []
    i = 0
    while i < n:
        if base[i] == patched[i]:
            i += 1
            continue
        start = i
        while i < n:
            if base[i] != patched[i]:
                i += 1
                continue
            eq = 0
            while i + eq < n and eq < 16 and base[i + eq] == patched[i + eq]:
                eq += 1
            if eq >= 16:
                break
            i += eq
        runs.append((start, bytes(patched[start:i])))
    if len(patched) > n:
        runs.append((n, bytes(patched[n:])))
    return runs


def generate_sxmp(exefs_dir: Path, mods_dir: Path, out_path: Path, zstd_level: int = 19) -> dict[str, str]:
    records = bytearray()
    records += struct.pack("<I", len(MODULES))
    summary: dict[str, str] = {}

    for mod_name in MODULES:
        nso_bytes = (exefs_dir / mod_name).read_bytes()
        patched_bytes = (mods_dir / f"{mod_name}.patched.bin").read_bytes()
        build_id, base_img = load_nso_image(nso_bytes, len(patched_bytes))
        runs = diff_runs(base_img, patched_bytes)
        expected_sha256 = hashlib.sha256(patched_bytes).digest()

        aux_items: list[tuple[str, bytes]] = []
        for ext in AUX_EXTS:
            p = mods_dir / f"{mod_name}{ext}"
            if p.is_file():
                aux_items.append((ext, p.read_bytes()))
        if mod_name == "main":
            for extra in ("nso_layout.tsv", "gates.tsv"):
                p = mods_dir / extra
                if p.is_file():
                    aux_items.append((extra, p.read_bytes()))

        records += build_id
        records += expected_sha256
        records += struct.pack("<III", len(patched_bytes), len(runs), len(aux_items))
        for off, data in runs:
            records += struct.pack("<II", off, len(data))
            records += data
        for name, data in aux_items:
            nb = name.encode("utf-8")
            records += struct.pack("<HI", len(nb), len(data))
            records += nb
            records += data

        summary[f"{mod_name}:{build_id.hex()[:8]}"] = (
            f"runs={len(runs)} diff_bytes={sum(len(d) for _, d in runs)} aux={len(aux_items)}"
        )

    raw = bytes(records)
    comp = zstd_mod.compress(raw, level=zstd_level)
    blob = MAGIC + struct.pack("<III", VERSION, len(raw), len(comp)) + comp
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Build SXMP compact mod-patch asset for Sonic Origins.")
    ap.add_argument("--exefs", type=Path, required=True, help="Extracted ExeFS directory (from porter extract/<ver>/exefs)")
    ap.add_argument("--mods", type=Path, required=True, help="Rewritten patched_<ver> directory")
    ap.add_argument("--out", type=Path, required=True, help="Output origins_mods.bin path")
    ap.add_argument("--zstd-level", type=int, default=19)
    args = ap.parse_args()

    summary = generate_sxmp(args.exefs, args.mods, args.out, zstd_level=args.zstd_level)
    print(f"Wrote {args.out} ({args.out.stat().st_size} bytes):")
    for k, info in summary.items():
        print(f"  {k}: {info}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
