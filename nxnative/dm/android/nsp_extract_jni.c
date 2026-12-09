// JNI bridge for NspExtractor.nativeExtractOrigins + APK asset installation (optional origins_mods.bin / shaders.dmsv, env.txt, nx2a-data.json).
#include "nsp_extract.h"

#include <android/asset_manager.h>
#include <android/asset_manager_jni.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <jni.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct {
    JNIEnv *env;
    jobject cb_obj;
    jmethodID mid;
} jni_prog_ctx_t;

static void jni_progress_cb(
    void *ctx,
    const char *stage,
    uint64_t done_bytes,
    uint64_t total_bytes,
    uint32_t done_files,
    uint32_t total_files) {
    jni_prog_ctx_t *p = (jni_prog_ctx_t *)ctx;
    if (!p || !p->cb_obj || !p->mid) return;
    JNIEnv *env = p->env;
    jstring jstage = (*env)->NewStringUTF(env, stage ? stage : "");
    (*env)->CallVoidMethod(
        env, p->cb_obj, p->mid,
        jstage,
        (jlong)done_bytes,
        (jlong)total_bytes,
        (jint)done_files,
        (jint)total_files);
    if ((*env)->ExceptionCheck(env)) (*env)->ExceptionClear(env);
    if (jstage) (*env)->DeleteLocalRef(env, jstage);
}

static int read_optional_asset(AAssetManager *mgr, const char *asset_path, uint8_t **out_buf, size_t *out_len) {
    *out_buf = NULL;
    *out_len = 0;
    AAsset *a = AAssetManager_open(mgr, asset_path, AASSET_MODE_STREAMING);
    if (!a) return 0; // Optional asset not present
    off64_t len64 = AAsset_getLength64(a);
    if (len64 <= 0 || len64 > (64ll << 20)) {
        AAsset_close(a);
        return 0;
    }
    size_t len = (size_t)len64;
    uint8_t *buf = malloc(len);
    if (!buf) {
        AAsset_close(a);
        return -1;
    }
    size_t done = 0;
    while (done < len) {
        int r = AAsset_read(a, buf + done, len - done);
        if (r <= 0) {
            free(buf);
            AAsset_close(a);
            return -1;
        }
        done += (size_t)r;
    }
    AAsset_close(a);
    *out_buf = buf;
    *out_len = len;
    return 0;
}

static int copy_optional_asset_to_file(
    AAssetManager *mgr,
    const char *asset_path,
    const char *dst_path,
    const char *stage_label,
    jni_prog_ctx_t *pctx,
    char *err,
    size_t err_cap) {
    AAsset *a = AAssetManager_open(mgr, asset_path, AASSET_MODE_STREAMING);
    if (!a) return 0; // Optional asset not bundled
    uint64_t total = (uint64_t)AAsset_getLength64(a);
    int fd = open(dst_path, O_WRONLY | O_CREAT | O_TRUNC, 0664);
    if (fd < 0) {
        AAsset_close(a);
        snprintf(err, err_cap, "Failed to create %s: %s", dst_path, strerror(errno));
        return -1;
    }
    size_t buf_sz = 1u << 20;
    uint8_t *buf = malloc(buf_sz);
    if (!buf) {
        close(fd);
        AAsset_close(a);
        snprintf(err, err_cap, "Out of memory while copying shaders.");
        return -1;
    }
    jni_progress_cb(pctx, stage_label, 0, total, 0, 1);
    uint64_t done = 0;
    int rc = 0;
    for (;;) {
        int r = AAsset_read(a, buf, buf_sz);
        if (r < 0) {
            snprintf(err, err_cap, "Failed to read assets/%s.", asset_path);
            rc = -1;
            break;
        }
        if (r == 0) break;
        size_t wdone = 0;
        while (wdone < (size_t)r) {
            ssize_t w = write(fd, buf + wdone, (size_t)r - wdone);
            if (w < 0) {
                if (errno == EINTR) continue;
                snprintf(err, err_cap, "Failed to write %s: %s", dst_path, strerror(errno));
                rc = -1;
                break;
            }
            wdone += (size_t)w;
        }
        if (rc != 0) break;
        done += (uint64_t)r;
        jni_progress_cb(pctx, stage_label, done, total, 0, 1);
    }
    free(buf);
    close(fd);
    AAsset_close(a);
    if (rc == 0) jni_progress_cb(pctx, stage_label, total, total, 1, 1);
    return rc;
}

static int has_installed_aoc(const char *out_dir) {
    char aoc_path[1024];
    snprintf(aoc_path, sizeof(aoc_path), "%s/aoc", out_dir);
    DIR *d = opendir(aoc_path);
    if (!d) return 0;
    struct dirent *ent;
    int found = 0;
    while ((ent = readdir(d)) != NULL) {
        if (ent->d_name[0] >= '1' && ent->d_name[0] <= '9') {
            found = 1;
            break;
        }
    }
    closedir(d);
    return found;
}

static int ensure_aoc_env_line(const char *env_path, const char *out_dir, char *err, size_t err_cap) {
    FILE *f = fopen(env_path, "r");
    int has_aoc = 0;
    if (f) {
        char line[1024];
        while (fgets(line, sizeof(line), f)) {
            if (strncmp(line, "DM_AOC_DIR=", 11) == 0) {
                has_aoc = 1;
                break;
            }
        }
        fclose(f);
    }
    if (has_aoc) return 0;
    f = fopen(env_path, "a");
    if (!f) {
        snprintf(err, err_cap, "Failed to update env.txt with DM_AOC_DIR: %s", strerror(errno));
        return -1;
    }
    fprintf(f, "DM_AOC_DIR=%s/aoc\n", out_dir);
    fclose(f);
    return 0;
}

static int write_origins_configs(const char *out_dir, char *err, size_t err_cap) {
    char p[1024];
    snprintf(p, sizeof(p), "%s/env.txt", out_dir);
    int aoc_present = has_installed_aoc(out_dir);

    if (access(p, F_OK) != 0) {
        int fd = open(p, O_WRONLY | O_CREAT | O_TRUNC, 0664);
        if (fd < 0) {
            snprintf(err, err_cap, "Failed to create env.txt: %s", strerror(errno));
            return -1;
        }
        char env_buf[2048];
        int len = snprintf(
            env_buf, sizeof(env_buf),
            "# Written by nx2android on-device setup for Sonic Origins (01009FB016286000)\n"
            "DM_LANG=en-US\n%s%s%s",
            aoc_present ? "DM_AOC_DIR=" : "",
            aoc_present ? out_dir : "",
            aoc_present ? "/aoc\n" : "");
        ssize_t w = write(fd, env_buf, (size_t)len);
        close(fd);
        if (w != (ssize_t)len) {
            snprintf(err, err_cap, "Failed to write env.txt.");
            return -1;
        }
    } else if (aoc_present) {
        if (ensure_aoc_env_line(p, out_dir, err, err_cap) != 0) return -1;
    }

    snprintf(p, sizeof(p), "%s/nx2a-data.json", out_dir);
    int fd = open(p, O_WRONLY | O_CREAT | O_TRUNC, 0664);
    if (fd < 0) {
        snprintf(err, err_cap, "Failed to create nx2a-data.json: %s", strerror(errno));
        return -1;
    }
    static const char meta_json[] =
        "{\n"
        "  \"title_id\": \"01009FB016286000\",\n"
        "  \"name\": \"Sonic Origins\",\n"
        "  \"package\": \"org.nx2a.t01009fb016286000\",\n"
        "  \"language\": \"en-US\",\n"
        "  \"programs\": [\n"
        "    {\"index\": 0, \"title_id\": \"01009FB016286000\", \"name\": \"Sonic Origins\", \"data\": \".\"}\n"
        "  ]\n"
        "}\n";
    ssize_t w = write(fd, meta_json, sizeof(meta_json) - 1);
    close(fd);
    if (w != (ssize_t)(sizeof(meta_json) - 1)) {
        snprintf(err, err_cap, "Failed to write nx2a-data.json.");
        return -1;
    }
    return 0;
}

__attribute__((visibility("default"))) JNIEXPORT jstring JNICALL
Java_org_nx2a_NspExtractor_nativeExtractOrigins(
    JNIEnv *env,
    jclass cls,
    jint base_fd,
    jint update_fd,
    jintArray dlc_fds_arr,
    jbyteArray keys_arr,
    jobject asset_mgr_obj,
    jstring out_dir_j,
    jboolean dlc_only,
    jobject cb_obj) {
    (void)cls;
    char err[512] = "";
    if (!keys_arr || !asset_mgr_obj || !out_dir_j) {
        return (*env)->NewStringUTF(env, "Invalid extraction launch arguments.");
    }

    const char *out_dir = (*env)->GetStringUTFChars(env, out_dir_j, NULL);
    jsize keys_len = (*env)->GetArrayLength(env, keys_arr);
    jbyte *keys_bytes = (*env)->GetByteArrayElements(env, keys_arr, NULL);
    if (!out_dir || !keys_bytes || keys_len <= 0) {
        if (keys_bytes) (*env)->ReleaseByteArrayElements(env, keys_arr, keys_bytes, JNI_ABORT);
        if (out_dir) (*env)->ReleaseStringUTFChars(env, out_dir_j, out_dir);
        return (*env)->NewStringUTF(env, "Failed to read prod.keys or destination directory.");
    }

    jsize dlc_count = 0;
    jint *dlc_fds = NULL;
    if (dlc_fds_arr) {
        dlc_count = (*env)->GetArrayLength(env, dlc_fds_arr);
        if (dlc_count > 0) {
            dlc_fds = (*env)->GetIntArrayElements(env, dlc_fds_arr, NULL);
        }
    }

    AAssetManager *mgr = AAssetManager_fromJava(env, asset_mgr_obj);
    if (!mgr) {
        if (dlc_fds) (*env)->ReleaseIntArrayElements(env, dlc_fds_arr, dlc_fds, JNI_ABORT);
        (*env)->ReleaseByteArrayElements(env, keys_arr, keys_bytes, JNI_ABORT);
        (*env)->ReleaseStringUTFChars(env, out_dir_j, out_dir);
        return (*env)->NewStringUTF(env, "Failed to open APK AssetManager.");
    }

    jni_prog_ctx_t pctx = { .env = env, .cb_obj = cb_obj, .mid = NULL };
    if (cb_obj) {
        jclass cbc = (*env)->GetObjectClass(env, cb_obj);
        if (cbc) {
            pctx.mid = (*env)->GetMethodID(env, cbc, "onProgress", "(Ljava/lang/String;JJII)V");
            (*env)->DeleteLocalRef(env, cbc);
        }
        if ((*env)->ExceptionCheck(env)) (*env)->ExceptionClear(env);
    }

    uint8_t *sxmp_buf = NULL;
    size_t sxmp_len = 0;
    (void)read_optional_asset(mgr, "patches/origins_mods.bin", &sxmp_buf, &sxmp_len);

    int dlc_installed = 0;
    unsigned flags = dlc_only ? DM_EXTRACT_DLC_ONLY : 0u;
    int rc = dm_origins_extract(
        (int)base_fd,
        (int)update_fd,
        (const int *)dlc_fds,
        (size_t)(dlc_count > 0 ? dlc_count : 0),
        (const uint8_t *)keys_bytes,
        (size_t)keys_len,
        sxmp_buf,
        sxmp_len,
        out_dir,
        flags,
        jni_progress_cb,
        &pctx,
        &dlc_installed,
        err,
        sizeof(err));
    free(sxmp_buf);

    if (rc == 0 && !dlc_only) {
        char dst[1024];
        snprintf(dst, sizeof(dst), "%s/shaders.dmsv", out_dir);
        rc = copy_optional_asset_to_file(mgr, "shaders/origins.dmsv", dst, "Sonic Origins: shaders", &pctx, err, sizeof(err));
    }
    if (rc == 0) {
        rc = write_origins_configs(out_dir, err, sizeof(err));
    }

    if (dlc_fds) (*env)->ReleaseIntArrayElements(env, dlc_fds_arr, dlc_fds, JNI_ABORT);
    (*env)->ReleaseByteArrayElements(env, keys_arr, keys_bytes, JNI_ABORT);
    (*env)->ReleaseStringUTFChars(env, out_dir_j, out_dir);

    return (rc == 0) ? NULL : (*env)->NewStringUTF(env, err[0] ? err : "Unknown extraction error.");
}
