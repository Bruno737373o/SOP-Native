#!/usr/bin/env python3
"""
Patcher para aplicar mods RSDKv5U do Sonic Origins (formato HedgeModManager,
com pastas Sonic1u/Data, Sonic2u/Data, SonicCDu/Data) nos arquivos .rsdk da
recompilação nx2android / SOP-Native (Switch).

Uso (Termux / PC / GitHub Actions):
  python3 origins_mod_patcher.py \
    --romfs /storage/emulated/0/Android/data/org.nx2a.t01009fb016286000/files/RomFS \
    --mod OriginsMenuRevamp.zip \
    --out /storage/emulated/0/Android/data/org.nx2a.t01009fb016286000/files/mods/OriginsMenuRevamp
"""

import argparse
import hashlib
import os
import struct
import sys
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

ANDROID_BASE = Path("/storage/emulated/0/Android/data/org.nx2a.t01009fb016286000/files")
TARGET_PACKS = ("Sonic1u.rsdk", "Sonic2u.rsdk", "SonicCDu.rsdk")
RSDKV5_MAGIC = b"RSDKv5"


def md5_rsdk_path(rel_path: str) -> bytes:
    """RSDKv5 indexa arquivos pelo MD5 do caminho relativo em minúsculas (ex: data/scripts/title/start.txt)."""
    norm = rel_path.replace("\\", "/").lstrip("/").lower()
    return hashlib.md5(norm.encode("utf-8")).digest()


def read_rsdkv5(rsdk_path: Path) -> List[Tuple[bytes, int, bytes]]:
    """
    Lê um pacote RSDKv5 e retorna lista de (hash16, encrypted_flag, raw_bytes).
    Mantém os bytes originais intactos (mesmo os criptografados) para não alterar arquivos não modificados.
    """
    raw = rsdk_path.read_bytes()
    if len(raw) < 8 or raw[:6] != RSDKV5_MAGIC:
        raise ValueError(f"{rsdk_path} não tem cabeçalho RSDKv5 válido (encontrado: {raw[:6]!r}).")

    file_count = struct.unpack_from("<H", raw, 6)[0]
    table_start = 8
    entry_size = 24  # 16 (md5) + 4 (offset) + 4 (size | encrypted_bit)

    if len(raw) < table_start + file_count * entry_size:
        raise ValueError(f"{rsdk_path} está truncado na tabela de arquivos.")

    entries: List[Tuple[bytes, int, bytes]] = []
    for i in range(file_count):
        pos = table_start + i * entry_size
        file_hash = raw[pos : pos + 16]
        offset, size_raw = struct.unpack_from("<II", raw, pos + 16)
        encrypted = 1 if (size_raw & 0x80000000) else 0
        size = size_raw & 0x7FFFFFFF
        if offset + size > len(raw):
            raise ValueError(f"{rsdk_path}: entrada #{i} aponta fora do arquivo ({offset}+{size} > {len(raw)}).")
        entries.append((file_hash, encrypted, raw[offset : offset + size]))

    return entries


def write_rsdkv5(out_path: Path, entries: List[Tuple[bytes, int, bytes]]) -> None:
    """Grava um pacote RSDKv5 válido com offsets recalculados."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    file_count = len(entries)
    if file_count > 0xFFFF:
        raise ValueError(f"Limite RSDKv5 excedido: {file_count} arquivos (máximo 65535).")

    data_offset = 8 + file_count * 24
    table_buf = bytearray()
    data_buf = bytearray()

    cur_offset = data_offset
    for file_hash, encrypted, payload in entries:
        size = len(payload)
        size_raw = size | (0x80000000 if encrypted else 0)
        table_buf.extend(file_hash)
        table_buf.extend(struct.pack("<II", cur_offset, size_raw))
        data_buf.extend(payload)
        cur_offset += size

    with out_path.open("wb") as f:
        f.write(RSDKV5_MAGIC)
        f.write(struct.pack("<H", file_count))
        f.write(table_buf)
        f.write(data_buf)


def load_mod_files(mod_source: Path) -> Dict[str, Dict[str, bytes]]:
    """
    Carrega arquivos do mod separados por jogo:
    { "Sonic1u": { "data/...": bytes, ... }, "Sonic2u": {...}, "SonicCDu": {...} }
    Aceita tanto .zip quanto pasta já extraída.
    """
    result: Dict[str, Dict[str, bytes]] = {
        "Sonic1u": {},
        "Sonic2u": {},
        "SonicCDu": {},
    }

    def classify_and_store(rel: str, content: bytes) -> None:
        parts = [p for p in rel.replace("\\", "/").split("/") if p]
        for game in ("Sonic1u", "Sonic2u", "SonicCDu"):
            if game in parts:
                idx = parts.index(game)
                sub_parts = parts[idx + 1 :]
                if sub_parts and sub_parts[0].lower() == "data":
                    sub_path = "/".join(sub_parts)
                    result[game][sub_path] = content
                break

    if mod_source.is_file() and mod_source.suffix.lower() == ".zip":
        with zipfile.ZipFile(mod_source, "r") as zf:
            for info in zf.infolist():
                if not info.is_dir():
                    classify_and_store(info.filename, zf.read(info.filename))
    elif mod_source.is_dir():
        for p in mod_source.rglob("*"):
            if p.is_file():
                classify_and_store(str(p.relative_to(mod_source)), p.read_bytes())
    else:
        raise FileNotFoundError(f"Mod não encontrado: {mod_source}")

    return result


def find_rsdk_packs(romfs_dir: Path) -> Dict[str, Path]:
    """Localiza Sonic1u.rsdk, Sonic2u.rsdk e SonicCDu.rsdk dentro do RomFS."""
    found: Dict[str, Path] = {}
    targets_lower = {name.lower(): name for name in TARGET_PACKS}
    for p in romfs_dir.rglob("*.rsdk"):
        if p.is_file():
            key = p.name.lower()
            if key in targets_lower:
                canon = targets_lower[key]
                found[canon] = p
    return found


def patch_pack(rsdk_in: Path, rsdk_out: Path, mod_files: Dict[str, bytes]) -> Tuple[int, int]:
    """Aplica os arquivos do mod em um pacote .rsdk. Retorna (substituídos, adicionados)."""
    entries = read_rsdkv5(rsdk_in)
    index_by_hash: Dict[bytes, int] = {h: i for i, (h, _, _) in enumerate(entries)}

    replaced = 0
    added = 0
    for rel_path, content in sorted(mod_files.items()):
        h = md5_rsdk_path(rel_path)
        if h in index_by_hash:
            idx = index_by_hash[h]
            entries[idx] = (h, 0, content)  # arquivos do mod ficam descriptografados (flag 0)
            replaced += 1
        else:
            index_by_hash[h] = len(entries)
            entries.append((h, 0, content))
            added += 1

    write_rsdkv5(rsdk_out, entries)
    return replaced, added


def main() -> int:
    default_romfs = ANDROID_BASE / "RomFS" if ANDROID_BASE.exists() else Path("RomFS")
    default_out = (
        ANDROID_BASE / "mods" / "OriginsMenuRevamp"
        if ANDROID_BASE.exists()
        else Path("OriginsMenuRevamp_Overlay")
    )

    parser = argparse.ArgumentParser(
        description="Aplica OriginsMenuRevamp (ou mods RSDKv5U) nos .rsdk do Sonic Origins para DM_ROMFS_OVERLAY."
    )
    parser.add_argument("--romfs", type=Path, default=default_romfs, help="Pasta RomFS original do jogo")
    parser.add_argument("--mod", type=Path, default=Path("OriginsMenuRevamp.zip"), help="Arquivo .zip ou pasta do mod")
    parser.add_argument("--out", type=Path, default=default_out, help="Pasta de saída para DM_ROMFS_OVERLAY")
    args = parser.parse_args()

    if not args.romfs.exists():
        print(f"[ERRO] Pasta RomFS não encontrada: {args.romfs}", file=sys.stderr)
        return 1

    mod_data = load_mod_files(args.mod)
    packs = find_rsdk_packs(args.romfs)

    if not packs:
        print(f"[ERRO] Nenhum Sonic1u.rsdk / Sonic2u.rsdk / SonicCDu.rsdk encontrado em {args.romfs}", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    print(f"RomFS: {args.romfs}")
    print(f"Saída (overlay): {args.out}\n")

    for game in ("Sonic1u", "Sonic2u", "SonicCDu"):
        pack_name = f"{game}.rsdk"
        if pack_name not in packs:
            print(f"[AVISO] {pack_name} não encontrado no RomFS; pulando.")
            continue
        files = mod_data.get(game, {})
        if not files:
            print(f"[AVISO] Nenhum arquivo de mod para {game}; pulando.")
            continue

        src_pack = packs[pack_name]
        rel_pack = src_pack.relative_to(args.romfs)
        dst_pack = args.out / rel_pack

        replaced, added = patch_pack(src_pack, dst_pack, files)
        print(f"[OK] {rel_pack}: {replaced} substituídos, {added} adicionados -> {dst_pack}")

    print("\nPronto! Adicione no seu env.txt:")
    print(f"DM_ROMFS_OVERLAY={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
