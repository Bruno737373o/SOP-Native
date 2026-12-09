package org.nx2a;

import android.content.res.AssetManager;

public final class NspExtractor {
    static {
        System.loadLibrary("dmhost");
    }

    public interface Progress {
        void onProgress(String stage, long doneBytes, long totalBytes, int doneFiles, int totalFiles);
    }

    /**
     * Extract Sonic Origins base NSP/XCI, optional update NSP (updateFd = -1 if none),
     * and optional DLC NSPs (dlcFds = empty/null if none).
     * Returns null on success, or a UTF-8 error message on failure.
     */
    public static native String nativeExtractOrigins(
            int baseFd,
            int updateFd,
            int[] dlcFds,
            byte[] keysBytes,
            AssetManager assets,
            String outDir,
            boolean dlcOnly,
            Progress callback);

    private NspExtractor() {}
}
