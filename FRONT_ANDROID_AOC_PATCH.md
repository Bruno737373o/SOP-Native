# Patch em `nxnative/dm/android/front_android.c` para autodeteção de DLC (`DM_AOC_DIR`)

Em `android_main()` (por volta da linha 2668 de `nxnative/dm/android/front_android.c`, logo após `setenv("DM_VK_SHADERS", p, 0);`), adicione:

```c
    // Auto-detect on-device extracted DLCs (<filesDir>/aoc) if DM_AOC_DIR was not already set by env.txt
    if (!getenv("DM_AOC_DIR")) {
        snprintf(p, sizeof p, "%s/aoc", g_root);
        struct stat aoc_st;
        if (stat(p, &aoc_st) == 0 && S_ISDIR(aoc_st.st_mode)) {
            setenv("DM_AOC_DIR", p, 0);
            LOG("NX2A host on Android: auto-detected DLC directory DM_AOC_DIR=%s", p);
        }
    }
```

Isso garante que `nn::aoc::CountAddOnContent`, `nn::aoc::ListAddOnContent` (`hle_misc.c`) e `nn::fs::MountAddOnContent` (`hle_fs.c`) montem automaticamente `<filesDir>/aoc/<index>/` mesmo que o usuário adicione DLCs depois ou remova/recrie `env.txt`.
