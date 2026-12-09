#!/usr/bin/env python3
"""Generate SXMP compact binary mod-patch asset for Sonic Origins (single-program).

Reads raw ExeFS NSOs (from porter's extract/<ver>/ExeFS) and the rewritten
Android patched_<ver> directories, diffs the decompressed NSO images against
<mod>.patched.bin, bundles companion TSV metadata, and compresses with zstd.
Supports either a single (--exefs, --mods) pair or --build-dir to auto-bundle
all available versions (e.g. Base + Update) deduplicated by NSO build_id.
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


def discover_pairs(build_dir: Path) -> list[tuple[str, Path, Path]]:
    android_dir = build_dir / "android"
    extract_dir = build_dir / "extract"
    pairs: list[tuple[str, Path, Path]] = []
    if not android_dir.is_dir():
        raise FileNotFoundError(f"Missing android directory under {build_dir}")
    for mods_dir in sorted(android_dir.glob("patched_*")):
        if not mods_dir.is_dir():
            continue
        ver = mods_dir.name[len("patched_") :]
        exefs_dir = None
        for sub in ("ExeFS", "exefs"):
            cand = extract_dir / ver / sub
            if (cand / "main").is_file():
                exefs_dir = cand
                break
        if exefs_dir is None:
            continue
        pairs.append((ver, exefs_dir, mods_dir))
    if not pairs:
        raise FileNotFoundError(
            f"No matching patched_<ver> + extract/<ver>/ExeFS pairs found under {build_dir}"
        )
    return pairs


def generate_sxmp(
    pairs: list[tuple[str, Path, Path]],
    out_path: Path,
    zstd_level: int = 19,
) -> dict[str, str]:
    seen_build_ids: set[bytes] = set()
    mod_records: list[bytes] = []
    summary: dict[str, str] = {}

    for ver, exefs_dir, mods_dir in pairs:
        for mod_name in MODULES:
            nso_path = exefs_dir / mod_name
            patched_path = mods_dir / f"{mod_name}.patched.bin"
            if not nso_path.is_file() or not patched_path.is_file():
                continue

            nso_bytes = nso_path.read_bytes()
            patched_bytes = patched_path.read_bytes()
            build_id, base_img = load_nso_image(nso_bytes, len(patched_bytes))
            if build_id in seen_build_ids:
                continue
            seen_build_ids.add(build_id)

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

            rec = bytearray()
            rec += build_id
            rec += expected_sha256
            rec += struct.pack("<III", len(patched_bytes), len(runs), len(aux_items))
            for off, data in runs:
                rec += struct.pack("<II", off, len(data))
                rec += data
            for name, data in aux_items:
                nb = name.encode("utf-8")
                rec += struct.pack("<HI", len(nb), len(data))
                rec += nb
                rec += data
            mod_records.append(bytes(rec))

            summary[f"{ver}/{mod_name}:{build_id.hex()[:8]}"] = (
                f"runs={len(runs)} diff_bytes={sum(len(d) for _, d in runs)} aux={len(aux_items)}"
            )

    if not mod_records:
        raise RuntimeError("No valid NSO/patched module pairs were encoded.")

    raw = struct.pack("<I", len(mod_records)) + b"".join(mod_records)
    comp = zstd_mod.compress(raw, level=zstd_level)
    blob = MAGIC + struct.pack("<III", VERSION, len(raw), len(comp)) + comp
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Build SXMP compact mod-patch asset for Sonic Origins.")
    ap.add_argument("--build-dir", type=Path, help="Porter build dir (<game>/<tid>_build) to auto-bundle all versions")
    ap.add_argument("--exefs", type=Path, help="Extracted ExeFS directory (from porter extract/<ver>/ExeFS)")
    ap.add_argument("--mods", type=Path, help="Rewritten android/patched_<ver> directory")
    ap.add_argument("--out", type=Path, required=True, help="Output origins_mods.bin path")
    ap.add_argument("--zstd-level", type=int, default=19)
    args = ap.parse_args()

    if args.build_dir:
        pairs = discover_pairs(args.build_dir)
    elif args.exefs and args.mods:
        pairs = [(args.mods.name.removeprefix("patched_"), args.exefs, args.mods)]
    else:
        ap.error("Provide --build-dir or both --exefs and --mods")

    summary = generate_sxmp(pairs, args.out, zstd_level=args.zstd_level)
    print(f"Wrote {args.out} ({args.out.stat().st_size} bytes):")
    for k, info in summary.items():
        print(f"  {k}: {info}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
