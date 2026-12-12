#!/usr/bin/env python3
"""
Otimizador de env.txt e correção do menu 3D (ilhas) para Sonic Origins (SOP-Native / nx2android).

Uso no Termux (Android):
  python3 origins_env_optimizer.py --profile fix-islands
  python3 origins_env_optimizer.py --profile mali
  python3 origins_env_optimizer.py --profile performance
  python3 origins_env_optimizer.py --profile diag
"""

import argparse
from pathlib import Path

DEFAULT_ENV = Path("/storage/emulated/0/Android/data/org.nx2a.t01009fb016286000/files/env.txt")

PROFILES = {
    # Corrige ilhas 3D invisíveis no menu + mantém otimizações seguras de CPU/Vulkan
    "fix-islands": {
        "DM_VK_UBWC": "0",
        "DM_VK_FDZ": "1",
        "DM_VK_ORDER_KEEP": "0",
        "DM_VK_MIP_MAX": "0",
        "DM_VK_BC_DRAW": "0",
        "DM_NVN_CPU_TEX2D_FIRST_USE": "0",
        "DM_VK_FAST_CLEAR": "0",
        "DM_VK_DROP_UNUSED_DEP": "0",
        "DM_NVN_ASYNC": "1",
        "DM_VK_SETSPLIT": "1",
        "DM_VK_CB_DRAWS": "0",
        "DM_VK_LRZ_TOUCH": "0",
        "DM_VK_ZEROCOPY_LAZY": "1",
        "DM_VK_NARROW_OP_BARRIER": "1",
        "DM_VK_FP16_CS": "0",
        "DM_PIN_REPLAY": "perf",
        "DM_PIN_GUEST": "perf",
        "DM_ADAPTIVE_FPS": "0",
        "DM_GPU_TURBO": "0",
        "DM_MOTION": "0",
        "DM_SHAKE_G": "0",
    },
    # Otimizado para GPUs ARM Mali (Bifrost / Valhall): FP16 em fragment, tiler/CB limitado e sem UBWC/LRZ
    "mali": {
        "DM_VK_UBWC": "0",
        "DM_VK_FDZ": "1",
        "DM_VK_ORDER_KEEP": "0",
        "DM_VK_MIP_MAX": "0",
        "DM_VK_BC_DRAW": "0",
        "DM_NVN_CPU_TEX2D_FIRST_USE": "0",
        "DM_VK_FAST_CLEAR": "0",
        "DM_VK_DROP_UNUSED_DEP": "0",
        "DM_NVN_ASYNC": "1",
        "DM_VK_SETSPLIT": "1",
        "DM_VK_CB_DRAWS": "64",
        "DM_VK_LRZ_TOUCH": "0",
        "DM_VK_ZEROCOPY_LAZY": "1",
        "DM_VK_NARROW_OP_BARRIER": "1",
        "DM_VK_FP16": "1",
        "DM_VK_FP16_CS": "0",
        "DM_VK_SWAP_IMAGES": "2",
        "DM_VK_PQ_MAX": "1",
        "DM_PIN_REPLAY": "perf",
        "DM_PIN_GUEST": "perf",
        "DM_ADAPTIVE_FPS": "0",
        "DM_GPU_TURBO": "0",
        "DM_MOTION": "0",
        "DM_SHAKE_G": "0",
    },
    # Máxima performance em Adreno/Turnip após confirmar que as ilhas aparecem
    "performance": {
        "DM_VK_UBWC": "11",
        "DM_VK_FDZ": "1",
        "DM_VK_ORDER_KEEP": "1",
        "DM_VK_MIP_MAX": "0",
        "DM_VK_BC_DRAW": "0",
        "DM_NVN_CPU_TEX2D_FIRST_USE": "0",
        "DM_VK_FAST_CLEAR": "1",
        "DM_VK_DROP_UNUSED_DEP": "1",
        "DM_NVN_ASYNC": "1",
        "DM_VK_SETSPLIT": "1",
        "DM_VK_CB_DRAWS": "0",
        "DM_VK_LRZ_TOUCH": "0",
        "DM_VK_ZEROCOPY_LAZY": "1",
        "DM_VK_NARROW_OP_BARRIER": "1",
        "DM_VK_FP16": "1",
        "DM_VK_FP16_CS": "0",
        "DM_PIN_REPLAY": "perf",
        "DM_PIN_GUEST": "perf",
        "DM_ADAPTIVE_FPS": "0",
        "DM_GPU_TURBO": "0",
        "DM_VK_SWAP_IMAGES": "3",
        "DM_VK_PQ_MAX": "1",
        "DM_MOTION": "0",
        "DM_SHAKE_G": "0",
    },
    # Modo diagnóstico para capturar pipelines/shaders no logcat
    "diag": {
        "DM_VK_UBWC": "0",
        "DM_VK_FDZ": "1",
        "DM_VK_ORDER_KEEP": "0",
        "DM_VK_MIP_MAX": "0",
        "DM_VK_BC_DRAW": "0",
        "DM_NVN_CPU_TEX2D_FIRST_USE": "0",
        "DM_VK_PIPE_LOG": "1",
        "DM_NVN_LOG": "1",
    },
}


def update_env_file(env_path: Path, updates: dict[str, str]) -> None:
    env_path.parent.mkdir(parents=True, exist_ok=True)
    existing_lines: list[str] = []
    if env_path.is_file():
        existing_lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()

    kept: list[str] = []
    seen: set[str] = set()
    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            kept.append(line)
            continue
        k = stripped.split("=", 1)[0].strip()
        if k in updates:
            if k not in seen:
                kept.append(f"{k}={updates[k]}")
                seen.add(k)
        else:
            kept.append(line)

    for k, v in updates.items():
        if k not in seen:
            kept.append(f"{k}={v}")

    env_path.write_text("\n".join(kept) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Aplica perfis de otimização e correção do menu 3D no env.txt do Sonic Origins.")
    ap.add_argument("--env", type=Path, default=DEFAULT_ENV, help="Caminho do env.txt")
    ap.add_argument("--profile", choices=sorted(PROFILES.keys()), default="fix-islands", help="Perfil a aplicar")
    ap.add_argument("--ubwc", type=str, help="Sobrescreve DM_VK_UBWC (ex: 0 ou 11)")
    args = ap.parse_args()

    cfg = dict(PROFILES[args.profile])
    if args.ubwc is not None:
        cfg["DM_VK_UBWC"] = args.ubwc

    update_env_file(args.env, cfg)
    print(f"[OK] Perfil '{args.profile}' aplicado em: {args.env}")
    for k, v in cfg.items():
        print(f"  {k}={v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
