#!/usr/bin/env python3
"""
Aplica patches de otimização e correção de renderização (menu 3D / ilhas da Hedgehog Engine 2 + GPU Mali)
diretamente no código-fonte do repositório SOP-Native para o Title ID 01009FB016286000 (Sonic Origins).

Uso na raiz do repositório SOP-Native:
  python3 patch_sop_origins.py --repo .
"""

import argparse
from pathlib import Path

SXSG_EQ = "(DM_GAME_PROGRAM_ID & ~0xfffull) == 0x01005EA01C0FC000ull"
SXSG_NE = "(DM_GAME_PROGRAM_ID & ~0xfffull) != 0x01005EA01C0FC000ull"
BOTH_EQ = "((DM_GAME_PROGRAM_ID & ~0xfffull) == 0x01005EA01C0FC000ull || (DM_GAME_PROGRAM_ID & ~0xfffull) == 0x01009FB016286000ull)"
BOTH_NE = "((DM_GAME_PROGRAM_ID & ~0xfffull) != 0x01005EA01C0FC000ull && (DM_GAME_PROGRAM_ID & ~0xfffull) != 0x01009FB016286000ull)"

# Apenas variáveis com scope=profile em nxnative/dm/settings.tsv (debug ficam no front_android.c)
ANDROID_TSV_NEW = """# Android port profile for Sonic Origins (01009FB016286000)
status\texperimental
package\torg.nx2a.t01009fb016286000
orientation\tlandscape
env\tDM_NVN_ASYNC=1
env\tDM_VK_SETSPLIT=1
env\tDM_VK_CB_DRAWS=0
env\tDM_VK_FDZ=1
env\tDM_VK_UBWC=0
env\tDM_VK_ORDER_KEEP=0
env\tDM_VK_BC_DRAW=0
env\tDM_NVN_CPU_TEX2D_FIRST_USE=0
env\tDM_VK_NARROW_OP_BARRIER=1
env\tDM_VK_FP16_CS=0
env\tDM_PIN_REPLAY=perf
env\tDM_PIN_GUEST=perf
env\tDM_ADAPTIVE_FPS=0
env\tDM_GPU_TURBO=0
env\tDM_MOTION=0
env\tDM_SHAKE_G=0
"""


def patch_text_file(path: Path, replacements: list[tuple[str, str]]) -> bool:
    if not path.is_file():
        print(f"[AVISO] Arquivo não encontrado: {path}")
        return False
    src = path.read_text(encoding="utf-8")
    orig = src
    for old, new in replacements:
        if new in src:
            continue
        if old in src:
            src = src.replace(old, new)
        else:
            print(f"[AVISO] Padrão não encontrado em {path}: {old[:60]}...")
    if src != orig:
        path.write_text(src, encoding="utf-8")
        print(f"[OK] Atualizado: {path}")
        return True
    print(f"[OK] Sem alterações necessárias: {path}")
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Habilita otimizações HE2, correções de ilhas 3D e suporte Mali no SOP-Native.")
    ap.add_argument("--repo", type=Path, default=Path("."), help="Raiz do repositório SOP-Native")
    args = ap.parse_args()
    repo = args.repo.resolve()

    # 1. Atualiza android.tsv do Sonic Origins (somente scope=profile)
    android_tsv = repo / "nxnative/dm/games/01009FB016286000/android.tsv"
    if android_tsv.parent.is_dir():
        android_tsv.write_text(ANDROID_TSV_NEW, encoding="utf-8")
        print(f"[OK] Atualizado: {android_tsv}")

    # 2. Desativa order_keep no game.tsv para evitar descarte de barreiras em ilhas 3D
    patch_text_file(
        repo / "nxnative/dm/games/01009FB016286000/game.tsv",
        [("order_keep\ton", "order_keep\toff")],
    )

    # 3. Libera correção de G-buffer unorm8 da HE2 em gfx_vk_shader.c
    patch_text_file(
        repo / "nxnative/dm/android/gfx_vk_shader.c",
        [(f"if ({SXSG_NE}) return;", f"if ({BOTH_NE}) return;")],
    )

    # 4. Libera modo UBWC / sampler clamp HE2 em gfx_vk_tex.c
    patch_text_file(
        repo / "nxnative/dm/android/gfx_vk_tex.c",
        [(SXSG_EQ, BOTH_EQ)],
    )

    # 5. Libera otimizações de threads/Vulkan em front_android.c + ajustes automáticos para Sonic Origins e GPU Mali
    patch_text_file(
        repo / "nxnative/dm/android/front_android.c",
        [
            (
                f"if ({SXSG_EQ}) {{\n        setenv(\"DM_VK_ZEROCOPY_LAZY\"",
                f"if ((DM_GAME_PROGRAM_ID & ~0xfffull) == 0x01009FB016286000ull) {{\n"
                f"        setenv(\"DM_VK_MIP_MAX\", \"0\", 0);\n"
                f"        if (is_mali_device()) {{\n"
                f"            setenv(\"DM_VK_FP16\", \"1\", 0);\n"
                f"            setenv(\"DM_VK_FP16_CS\", \"0\", 0);\n"
                f"            setenv(\"DM_VK_UBWC\", \"0\", 0);\n"
                f"            setenv(\"DM_VK_PQ_MAX\", \"1\", 0);\n"
                f"        }}\n"
                f"    }}\n"
                f"    if ({BOTH_EQ}) {{\n        setenv(\"DM_VK_ZEROCOPY_LAZY\"",
            )
        ],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
