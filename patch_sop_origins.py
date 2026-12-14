#!/usr/bin/env python3
"""
Aplica patches de otimização, prevenção de crashes, correção do menu 3D (ilhas HE2),
suporte completo a GPU Mali, fix de subgroup Qualcomm (peanuts-native #2705),
otimização de áudio miniaudio e autodeteção de DLC (DM_AOC_DIR) no repositório SOP-Native
para o Title ID 01009FB016286000 (Sonic Origins).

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
env\tDM_AAUDIO_CALLBACK_MS=10
env\tDM_PIN_REPLAY=perf
env\tDM_PIN_GUEST=perf
env\tDM_ADAPTIVE_FPS=0
env\tDM_GPU_TURBO=0
env\tDM_MOTION=0
env\tDM_SHAKE_G=0
"""

AOC_PATCH_ANCHOR = '    snprintf(p, sizeof p, "%s/shaders.dmsv", g_root); setenv("DM_VK_SHADERS", p, 0);'
AOC_PATCH_CODE = '''    snprintf(p, sizeof p, "%s/shaders.dmsv", g_root); setenv("DM_VK_SHADERS", p, 0);
    // Auto-detect on-device extracted DLCs (<filesDir>/aoc) if DM_AOC_DIR was not already set by env.txt
    if (!getenv("DM_AOC_DIR")) {
        snprintf(p, sizeof p, "%s/aoc", g_root);
        struct stat aoc_st;
        if (stat(p, &aoc_st) == 0 && S_ISDIR(aoc_st.st_mode)) {
            setenv("DM_AOC_DIR", p, 0);
            LOG("NX2A host on Android: auto-detected DLC directory DM_AOC_DIR=%s", p);
        }
    }'''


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
    ap = argparse.ArgumentParser(description="Otimizações HE2, prevenção de crashes, Mali, fix Qualcomm subgroup e DLC no SOP-Native.")
    ap.add_argument("--repo", type=Path, default=Path("."), help="Raiz do repositório SOP-Native")
    args = ap.parse_args()
    repo = args.repo.resolve()

    # 0. Remove audiotoolbox_aaudio.c legado se audiotoolbox_miniaudio.c existir (evita duplicate symbol no ld.lld)
    miniaudio_c = repo / "nxnative/dm/android/miniaudio/audiotoolbox_miniaudio.c"
    legacy_aaudio_c = repo / "nxnative/dm/android/compat/audiotoolbox_aaudio.c"
    if miniaudio_c.is_file() and legacy_aaudio_c.is_file():
        legacy_aaudio_c.unlink()
        print(f"[OK] Removido arquivo legado conflitante: {legacy_aaudio_c}")

    # 1. Atualiza android.tsv do Sonic Origins (somente scope=profile)
    android_tsv = repo / "nxnative/dm/games/01009FB016286000/android.tsv"
    if android_tsv.parent.is_dir():
        android_tsv.write_text(ANDROID_TSV_NEW, encoding="utf-8")
        print(f"[OK] Atualizado: {android_tsv}")

    # 2. Desativa order_keep no game.tsv para evitar descarte de barreiras em ilhas 3D / crashes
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

    # 5. Evita prewarm multi-thread competindo por RAM (previne OOM/crash) em gfx_vk_exec_pipelines.inc
    patch_text_file(
        repo / "nxnative/dm/android/gfx_vk_exec_pipelines.inc",
        [(f"int sxsg = {SXSG_EQ};", f"int sxsg = {BOTH_EQ};")],
    )

    # 6. Libera subgroup 64 pinning em compute shaders HE2 apenas no Turnip (peanuts-native #2705: nunca pinar no driver proprietário Qualcomm)
    patch_text_file(
        repo / "nxnative/dm/android/gfx_vk_core.c",
        [
            (f"if ({SXSG_NE} || !local) return NULL;", f"if ({BOTH_NE} || !local) return NULL;"),
            ("if (V.props.vendorID != 0x5143u || V.sg_size != 128u ||",
             "if (V.props.vendorID != 0x5143u || !strcmp(vk_driver_kind(), \"qualcomm\") || V.sg_size != 128u ||"),
        ],
    )

    # 7. Libera filtro ADPF de threads em segundo plano em perf_android.c (evita perda de FPS)
    patch_text_file(
        repo / "nxnative/dm/android/perf_android.c",
        [(f"if ({SXSG_EQ}) {{", f"if ({BOTH_EQ}) {{")],
    )

    # 8. Aplica autodeteção de DLC + otimizações térmicas/CPU (QoS/spin) + proteção de crashes na Mali em front_android.c
    patch_text_file(
        repo / "nxnative/dm/android/front_android.c",
        [
            (AOC_PATCH_ANCHOR, AOC_PATCH_CODE),
            (
                f"if ({SXSG_EQ}) {{\n        setenv(\"DM_VK_ZEROCOPY_LAZY\"",
                f"if ((DM_GAME_PROGRAM_ID & ~0xfffull) == 0x01009FB016286000ull) {{\n"
                f"        setenv(\"DM_VK_MIP_MAX\", \"0\", 0);\n"
                f"        if (is_mali_device()) {{\n"
                f"            setenv(\"DM_VK_FP16\", \"2\", 0);\n"
                f"            setenv(\"DM_VK_FP16_CS\", \"0\", 0);\n"
                f"            setenv(\"DM_VK_UBWC\", \"0\", 0);\n"
                f"            setenv(\"DM_VK_PQ_MAX\", \"1\", 0);\n"
                f"            setenv(\"DM_VK_SWAP_IMAGES\", \"2\", 0);\n"
                f"            setenv(\"DM_VK_CB_DRAWS\", \"64\", 0);\n"
                f"            if (sxsg_sys_ram_mb() <= 6656ull) setenv(\"DM_VK_NOPREWARM\", \"1\", 0);\n"
                f"        }}\n"
                f"    }}\n"
                f"    if ({BOTH_EQ}) {{\n        setenv(\"DM_VK_ZEROCOPY_LAZY\"",
            ),
            (
                f"if ({SXSG_EQ}) {{\n          long max_mhz = sxsg_cpu_max_mhz();",
                f"if ({BOTH_EQ}) {{\n          long max_mhz = sxsg_cpu_max_mhz();",
            ),
        ],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
