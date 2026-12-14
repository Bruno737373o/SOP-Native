#!/usr/bin/env python3
"""
Adapta o runtime do SwitchRECOMP (PC Windows/Linux) para Android NDK (arm64-v8a) - Fase 1.
Uso: python3 patch_switchrecomp_android.py --repo /caminho/para/SwitchRECOMP
"""
import argparse
from pathlib import Path


BACKEND_ANDROID_C = r'''/* Backend Android (Fase 1: core + JNI/ANativeWindow hooks) para SwitchRECOMP */
#include "rt.h"
#include <android/log.h>
#include <android/native_window.h>
#include <android/native_window_jni.h>
#include <jni.h>

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "SwitchRECOMP", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "SwitchRECOMP", __VA_ARGS__)

static ANativeWindow* g_android_window = NULL;
static volatile u64 g_touch_buttons = 0;

void backend_ini(const char* k, const char* v) {
    (void)k; (void)v;
}

int video_has_gl(void) { return 0; }

void video_init(const char* title) {
    LOGI("video_init: %s (Android)", title ? title : "SwitchRECOMP");
}

void video_present_rgba(const u32* px, int w, int h, int stride) {
    if (!g_android_window || !px || w <= 0 || h <= 0) return;
    ANativeWindow_setBuffersGeometry(g_android_window, w, h, WINDOW_FORMAT_RGBA_8888);
    ANativeWindow_Buffer buf;
    if (ANativeWindow_lock(g_android_window, &buf, NULL) == 0) {
        u32* dst = (u32*)buf.bits;
        int copy_w = w < buf.width ? w : buf.width;
        int copy_h = h < buf.height ? h : buf.height;
        for (int y = 0; y < copy_h; y++) {
            memcpy(dst + (size_t)y * buf.stride, px + (size_t)y * stride, (size_t)copy_w * 4);
        }
        ANativeWindow_unlockAndPost(g_android_window);
    }
}

void video_poll(void) {
    g_pad.buttons = g_touch_buttons;
}

void frontend_frame(void) {
    /* Mantido leve no Android; controle de frame rate feito pelo swapchain/vsync */
}

JNIEXPORT void JNICALL
Java_org_switchrecomp_android_MainActivity_nativeSetSurface(JNIEnv* env, jobject thiz, jobject surface) {
    (void)thiz;
    if (g_android_window) {
        ANativeWindow_release(g_android_window);
        g_android_window = NULL;
    }
    if (surface) {
        g_android_window = ANativeWindow_fromSurface(env, surface);
    }
}

JNIEXPORT void JNICALL
Java_org_switchrecomp_android_MainActivity_nativeSetButtons(JNIEnv* env, jobject thiz, jlong mask) {
    (void)env; (void)thiz;
    g_touch_buttons = (u64)mask;
}
'''


def patch_plat_c(repo: Path) -> None:
    p = repo / "runtime" / "plat.c"
    text = p.read_text(encoding="utf-8", errors="replace")
    if "plat_message_android" in text:
        print("[skip] runtime/plat.c já adaptado para __ANDROID__")
        return

    old_block = (
        "#include <spawn.h>\n"
        "#include <sys/wait.h>\n"
        "extern char** environ;\n"
        "\n"
        "static void reap(void* p){ int st; waitpid((pid_t)(size_t)p,&st,0); }\n"
        "\n"
        "void plat_message(const char* text, int error, int wait){"
    )
    new_block = (
        "#if defined(__ANDROID__)\n"
        "/* plat_message_android */\n"
        "void plat_message(const char* text, int error, int wait){\n"
        "  (void)wait;\n"
        "  fprintf(stderr, \"[SwitchRECOMP %s] %s\\n\", error ? \"ERROR\" : \"INFO\", text ? text : \"\");\n"
        "}\n"
        "#else\n"
        "#include <spawn.h>\n"
        "#include <sys/wait.h>\n"
        "extern char** environ;\n"
        "\n"
        "static void reap(void* p){ int st; waitpid((pid_t)(size_t)p,&st,0); }\n"
        "\n"
        "void plat_message(const char* text, int error, int wait){"
    )
    if old_block not in text:
        raise RuntimeError("Bloco POSIX plat_message não encontrado em runtime/plat.c")

    idx = text.index(old_block)
    text = text[:idx] + new_block + text[idx + len(old_block):]

    # Close #endif right before the POSIX plat_install_crash_handler (after idx)
    marker = "void plat_install_crash_handler(void){"
    close_pos = text.index(marker, idx)
    text = text[:close_pos] + "#endif\n\n" + text[close_pos:]

    p.write_text(text, encoding="utf-8")
    print("[ok] runtime/plat.c adaptado para Android NDK")


def patch_snxvk_glue_c(repo: Path) -> None:
    p = repo / "runtime" / "snxvk_glue.c"
    if not p.exists():
        return
    text = p.read_text(encoding="utf-8", errors="replace")
    if "SWR_ANDROID_COMPAT" in text:
        print("[skip] runtime/snxvk_glue.c já adaptado")
        return

    text = text.replace(
        "#include <windows.h>",
        "/* SWR_ANDROID_COMPAT */\n"
        "#if defined(_WIN32)\n"
        "#include <windows.h>\n"
        "#else\n"
        "#include <stdint.h>\n"
        "#include <stdlib.h>\n"
        "typedef long LONG;\n"
        "typedef int64_t LONG64;\n"
        "#define _putenv(s) putenv((char*)(s))\n"
        "#define InterlockedIncrement(ptr) __atomic_add_fetch((ptr), 1, __ATOMIC_SEQ_CST)\n"
        "#define InterlockedDecrement(ptr) __atomic_sub_fetch((ptr), 1, __ATOMIC_SEQ_CST)\n"
        "#define InterlockedIncrement64(ptr) __atomic_add_fetch((ptr), 1, __ATOMIC_SEQ_CST)\n"
        "#endif",
        1,
    )
    p.write_text(text, encoding="utf-8")
    print("[ok] runtime/snxvk_glue.c adaptado para POSIX/Android")


def write_backend_android(repo: Path) -> None:
    p = repo / "runtime" / "backend_android.c"
    p.write_text(BACKEND_ANDROID_C, encoding="utf-8")
    print("[ok] runtime/backend_android.c criado")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="Caminho para o clone do SwitchRECOMP")
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    patch_plat_c(repo)
    patch_snxvk_glue_c(repo)
    write_backend_android(repo)


if __name__ == "__main__":
    main()