# miniaudio

Single-header audio playback and capture library by David Reid.

- Source: https://github.com/mackron/miniaudio
- Version: 0.11.26 (upstream commit `877ea4a`), `miniaudio.h` unmodified
- SHA-256 of `miniaudio.h`: `6b376c7fbb1352ba1e0e432ab66069b335ea9405e45cb6c30b97ef0f3c9c3e0e`
- License: public domain (Unlicense) or MIT No Attribution, your choice (`LICENSE`)

## Where it is used

The Android port's audio framework, `dm/android/miniaudio/`:

- `ma_config.h` selects the build: only the AAudio and OpenSL ES backends, no decoding, encoding, generation, node graph, engine or resource manager.
- `miniaudio.c` is the one translation unit that holds the implementation (`MINIAUDIO_IMPLEMENTATION`), compiled by `dm/android/build.py` with its own flags and its symbols hidden inside `libdmhost.so`.
- `audiotoolbox_miniaudio.c` implements the AudioToolbox output unit the host drives (`dm/host/hle_audio.c`) on a miniaudio playback device.

miniaudio loads `libaaudio.so` and `libOpenSLES.so` at run time, so a device without AAudio (or with a broken one) still plays through OpenSL ES.
