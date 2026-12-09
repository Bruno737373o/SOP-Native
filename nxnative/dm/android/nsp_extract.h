// On-device NSP/XCI / NCA3 / IVFC / BKTR (Update Patch + LZ4) / DLC (AoC) extractor for Sonic Origins.
#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef void (*dm_extract_progress_fn)(
    void *ctx,
    const char *stage,
    uint64_t done_bytes,
    uint64_t total_bytes,
    uint32_t done_files,
    uint32_t total_files);

typedef void (*dm_extract_file_hash_fn)(
    void *ctx,
    int program_index,
    const char *rel_path,
    uint64_t size,
    const uint8_t sha256[32]);

enum {
    // Stream and decompress all RomFS files in memory without writing RomFS files to disk.
    DM_EXTRACT_VERIFY_ONLY = 1u << 0,
    // Only extract ExeFS and apply optional SXMP mods (skip RomFS).
    DM_EXTRACT_EXEFS_ONLY  = 1u << 1,
    // Only extract DLCs (PublicData NCAs) into <out_dir>/aoc/<index>/ (skip base/update).
    DM_EXTRACT_DLC_ONLY    = 1u << 2,
};

typedef int (*dm_extract_want_hash_fn)(void *ctx, int program_index, const char *rel_path);

typedef struct {
    dm_extract_progress_fn progress_cb;
    void *progress_ctx;
    dm_extract_want_hash_fn want_hash_cb;
    dm_extract_file_hash_fn file_hash_cb;
    void *file_hash_ctx;
} dm_extract_callbacks_t;

// Extract Sonic Origins (01009fb016286000), optional Update (01009fb016286800, BKTR Indirect + AesCtrEx),
// and optional DLCs (01009fb016287001..N, PublicData -> <out_dir>/aoc/<index>/).
// Also supports Super-NSP / Super-XCI containing Base + Update + DLCs inside base_fd.
// update_fd may be -1 if no separate update NSP is provided.
// dlc_fds/dlc_count may be NULL/0 if no separate DLC NSPs are provided.
// sxmp_buf/sxmp_len may be NULL/0 if no SXMP patch bundle is embedded.
// Returns 0 on success, -1 on error (with UTF-8 message in err_buf).
int dm_origins_extract_ex(
    int base_fd,
    int update_fd,
    const int *dlc_fds,
    size_t dlc_count,
    const uint8_t *keys_buf,
    size_t keys_len,
    const uint8_t *sxmp_buf,
    size_t sxmp_len,
    const char *out_dir,
    unsigned flags,
    const dm_extract_callbacks_t *cbs,
    int *out_dlc_installed_count,
    char *err_buf,
    size_t err_cap);

int dm_origins_extract(
    int base_fd,
    int update_fd,
    const int *dlc_fds,
    size_t dlc_count,
    const uint8_t *keys_buf,
    size_t keys_len,
    const uint8_t *sxmp_buf,
    size_t sxmp_len,
    const char *out_dir,
    unsigned flags,
    dm_extract_progress_fn cb,
    void *cb_ctx,
    int *out_dlc_installed_count,
    char *err_buf,
    size_t err_cap);

#ifdef __cplusplus
}
#endif
