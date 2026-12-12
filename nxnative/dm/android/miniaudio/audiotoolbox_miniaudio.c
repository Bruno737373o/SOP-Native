#include <AudioToolbox/AudioToolbox.h>
#include <android/log.h>
#include <math.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "ma_config.h"
#include "miniaudio.h"
#include "audio_route_policy.h"

#define MA_TAG "dmhost"
enum { MAX_CH = 8, HOLD_MAX_S = 60, JANITOR_MS = 1000 };

struct dm_audio_component { int unused; };
struct dm_audio_unit {
    AudioStreamBasicDescription fmt; int have_fmt;
    AURenderCallbackStruct cb;
    int32_t frames_hint;
    ma_device dev; int dev_open;
    pthread_mutex_t op;
    _Atomic int32_t requested_device;
    _Atomic uint64_t sample_time;
    uint64_t stop_time;
    _Atomic int failed, held, in_cb, closing;
    _Atomic uint64_t held_frames;
    uint32_t fade_len, fade_pos, tail_pos;
    float gain, last[MAX_CH];
    struct dm_audio_unit *next;
};

static struct dm_audio_component g_output;
static _Atomic int32_t g_output_device;
static ma_context g_ctx;
static int g_ctx_ok;
static pthread_once_t g_ctx_once = PTHREAD_ONCE_INIT;
static pthread_mutex_t g_units_lock = PTHREAD_MUTEX_INITIALIZER;
static struct dm_audio_unit *g_units;
static pthread_once_t g_janitor_once = PTHREAD_ONCE_INIT;

void dm_aaudio_set_device(int32_t id) { atomic_store(&g_output_device, id); }
int32_t dm_aaudio_get_device(void) { return atomic_load(&g_output_device); }
int dm_aaudio_route_stale(AudioUnit u) { return u && atomic_load(&u->requested_device) != atomic_load(&g_output_device); }

static int env_int(const char *v, int def, int lo, int hi) {
    int n = v && *v ? atoi(v) : def;
    return n < lo ? lo : n > hi ? hi : n;
}

static void ma_log_sink(void *ud, ma_uint32 level, const char *msg) {
    (void)ud;
    if (level > MA_LOG_LEVEL_WARNING) return;
    __android_log_print(level == MA_LOG_LEVEL_ERROR ? ANDROID_LOG_ERROR : ANDROID_LOG_WARN, MA_TAG, "miniaudio: %s", msg);
}
static ma_log g_log;

static void ctx_init(void) {
    ma_backend order[2]; ma_uint32 n = 0;
    const char *b = getenv("DM_AUDIO_BACKEND");
    if (!b || !*b || !strcmp(b, "auto")) { order[n++] = ma_backend_aaudio; order[n++] = ma_backend_opensl; }
    else if (!strcmp(b, "opensl")) order[n++] = ma_backend_opensl;
    else order[n++] = ma_backend_aaudio;
    ma_context_config cc = ma_context_config_init();
    if (ma_log_init(NULL, &g_log) == MA_SUCCESS) { ma_log_register_callback(&g_log, ma_log_callback_init(ma_log_sink, NULL)); cc.pLog = &g_log; }
    ma_result r = ma_context_init(order, n, &cc, &g_ctx);
    g_ctx_ok = r == MA_SUCCESS;
    if (g_ctx_ok) __android_log_print(ANDROID_LOG_INFO, MA_TAG, "miniaudio %s: backend %s", ma_version_string(), ma_get_backend_name(g_ctx.backend));
    else __android_log_print(ANDROID_LOG_ERROR, MA_TAG, "[RED] miniaudio: no audio backend (%s)", ma_result_description(r));
}

static void dev_close(AudioUnit u) {
    if (!u->dev_open) return;
    atomic_store(&u->closing, 1);
    ma_device_uninit(&u->dev);
    u->dev_open = 0;
    atomic_store(&u->closing, 0);
}

static void *janitor(void *p) {
    (void)p;
    for (;;) {
        usleep(JANITOR_MS * 1000);
        pthread_mutex_lock(&g_units_lock);
        for (struct dm_audio_unit *u = g_units; u; u = u->next) {
            if (!atomic_load(&u->held) || pthread_mutex_trylock(&u->op)) continue;
            if (u->dev_open && atomic_load(&u->held) && atomic_load(&u->held_frames) > (uint64_t)(u->fmt.mSampleRate * HOLD_MAX_S)) {
                __android_log_print(ANDROID_LOG_INFO, MA_TAG, "miniaudio: output held for %d s, closing the stream", HOLD_MAX_S);
                dev_close(u);
            }
            pthread_mutex_unlock(&u->op);
        }
        pthread_mutex_unlock(&g_units_lock);
    }
    return NULL;
}
static void janitor_start(void) { pthread_t t; if (!pthread_create(&t, NULL, janitor, NULL)) pthread_detach(t); }

AudioComponent AudioComponentFindNext(AudioComponent after, const AudioComponentDescription *d) {
    return !after && d && d->componentType == kAudioUnitType_Output ? &g_output : NULL;
}
OSStatus AudioComponentInstanceNew(AudioComponent c, AudioComponentInstance *out) {
    if (c != &g_output) return kAudio_UnimplementedError;
    pthread_once(&g_ctx_once, ctx_init);
    if (!g_ctx_ok) return kAudio_UnimplementedError;
    pthread_once(&g_janitor_once, janitor_start);
    AudioUnit u = calloc(1, sizeof *u);
    if (!u) return -1;
    pthread_mutex_init(&u->op, NULL);
    pthread_mutex_lock(&g_units_lock); u->next = g_units; g_units = u; pthread_mutex_unlock(&g_units_lock);
    *out = u; return noErr;
}
OSStatus AudioUnitSetProperty(AudioUnit u, AudioUnitPropertyID id, AudioUnitScope scope, AudioUnitElement el, const void *data, UInt32 size) {
    (void)scope; (void)el;
    switch (id) {
    case kAudioUnitProperty_StreamFormat:
        if (size < sizeof u->fmt) return -50;
        memcpy(&u->fmt, data, sizeof u->fmt);
        if (u->fmt.mFormatID != kAudioFormatLinearPCM || (u->fmt.mFormatFlags & kAudioFormatFlagIsNonInterleaved)) return kAudioUnitErr_FormatNotSupported;
        if (!(u->fmt.mFormatFlags & kAudioFormatFlagIsFloat) && u->fmt.mBitsPerChannel != 16) return kAudioUnitErr_FormatNotSupported;
        if (u->fmt.mChannelsPerFrame < 1 || u->fmt.mChannelsPerFrame > MAX_CH) return kAudioUnitErr_FormatNotSupported;
        u->have_fmt = 1; return noErr;
    case kAudioUnitProperty_SetRenderCallback: if (size < sizeof u->cb) return -50; memcpy(&u->cb, data, sizeof u->cb); return noErr;
    case kAudioDevicePropertyBufferFrameSize: if (size >= 4) u->frames_hint = (int32_t)*(const UInt32 *)data; return noErr;
    default: return noErr;
    }
}
OSStatus AudioUnitInitialize(AudioUnit u) { return u->have_fmt && u->cb.inputProc ? noErr : -50; }

static int is_float(AudioUnit u) { return (u->fmt.mFormatFlags & kAudioFormatFlagIsFloat) != 0; }

static void write_tail(AudioUnit u, void *out, uint32_t frames) {
    uint32_t ch = u->fmt.mChannelsPerFrame, i = 0;
    if (is_float(u)) {
        float *o = out;
        for (; i < frames && u->tail_pos < u->fade_len; i++, u->tail_pos++) {
            float g = 1.0f - (float)u->tail_pos / (float)u->fade_len; g *= g;
            for (uint32_t c = 0; c < ch; c++) o[i * ch + c] = u->last[c] * g;
        }
        memset(o + (size_t)i * ch, 0, (size_t)(frames - i) * ch * sizeof *o);
    } else {
        int16_t *o = out;
        for (; i < frames && u->tail_pos < u->fade_len; i++, u->tail_pos++) {
            float g = 1.0f - (float)u->tail_pos / (float)u->fade_len; g *= g;
            for (uint32_t c = 0; c < ch; c++) o[i * ch + c] = (int16_t)lrintf(u->last[c] * g);
        }
        memset(o + (size_t)i * ch, 0, (size_t)(frames - i) * ch * sizeof *o);
    }
}

static inline float soft_clip(float x) {
    float a = fabsf(x);
    if (a <= 0.9f) return x;
    float y = 0.9f + 0.1f * tanhf((a - 0.9f) * 10.0f);
    return x < 0 ? -y : y;
}

static void shape(AudioUnit u, void *buf, uint32_t frames) {
    uint32_t ch = u->fmt.mChannelsPerFrame;
    int clip = u->gain > 1.0f;
    if (u->fade_pos < u->fade_len || u->gain != 1.0f) {
        for (uint32_t i = 0; i < frames; i++) {
            float g = u->gain;
            if (u->fade_pos < u->fade_len) { float f = (float)u->fade_pos++ / (float)u->fade_len; g *= f * f; }
            if (is_float(u)) {
                float *s = (float *)buf + (size_t)i * ch;
                for (uint32_t c = 0; c < ch; c++) { float v = s[c] * g; s[c] = clip ? soft_clip(v) : v; }
            } else {
                int16_t *s = (int16_t *)buf + (size_t)i * ch;
                for (uint32_t c = 0; c < ch; c++) {
                    float v = (float)s[c] * g;
                    if (clip) v = soft_clip(v / 32768.0f) * 32767.0f;
                    s[c] = (int16_t)(v > 32767.0f ? 32767 : v < -32768.0f ? -32768 : lrintf(v));
                }
            }
        }
    }
    if (!frames) return;
    if (is_float(u)) { const float *s = (const float *)buf + (size_t)(frames - 1) * ch; for (uint32_t c = 0; c < ch; c++) u->last[c] = s[c]; }
    else { const int16_t *s = (const int16_t *)buf + (size_t)(frames - 1) * ch; for (uint32_t c = 0; c < ch; c++) u->last[c] = (float)s[c]; }
}

static void on_data(ma_device *d, void *out, const void *in, ma_uint32 frames) {
    (void)in;
    AudioUnit u = d->pUserData;
    atomic_fetch_add(&u->in_cb, 1);
    if (atomic_load(&u->held) || atomic_load(&u->closing)) {
        write_tail(u, out, frames);
        atomic_fetch_add(&u->sample_time, (uint64_t)frames);
        atomic_fetch_add(&u->held_frames, (uint64_t)frames);
        atomic_fetch_sub(&u->in_cb, 1);
        return;
    }
    AudioBufferList bl = {1, {{u->fmt.mChannelsPerFrame, (UInt32)frames * u->fmt.mBytesPerFrame, out}}};
    AudioUnitRenderActionFlags fl = 0;
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    AudioTimeStamp ts = {.mSampleTime = (Float64)atomic_fetch_add(&u->sample_time, (uint64_t)frames), .mHostTime = (UInt64)t.tv_sec * 1000000000ull + (UInt64)t.tv_nsec};
    if (u->cb.inputProc(u->cb.inputProcRefCon, &fl, &ts, 0, (UInt32)frames, &bl)) memset(out, 0, (size_t)frames * u->fmt.mBytesPerFrame);
    else shape(u, out, frames);
    atomic_fetch_sub(&u->in_cb, 1);
}

static void on_notify(const ma_device_notification *n) {
    AudioUnit u = n->pDevice->pUserData;
    switch (n->type) {
    case ma_device_notification_type_rerouted: {
        int32_t was = atomic_exchange(&u->requested_device, 0);
        if (audio_route_fallback(&g_output_device, was))
            __android_log_print(ANDROID_LOG_WARN, MA_TAG, "miniaudio: selected device %d disconnected; falling back to system output", was);
        u->fade_pos = 0;
        __android_log_print(ANDROID_LOG_INFO, MA_TAG, "miniaudio: stream rerouted to the system output");
        break; }
    case ma_device_notification_type_stopped:
        if (!atomic_load(&u->closing)) {
            atomic_store(&u->failed, 1);
            __android_log_print(ANDROID_LOG_WARN, MA_TAG, "miniaudio: stream stopped by the system: the host's watchdog restarts it");
        }
        break;
    default: break;
    }
}

static OSStatus dev_open(AudioUnit u) {
    int32_t want = atomic_load(&g_output_device);
    atomic_store(&u->requested_device, want);
    int low_lat = env_int(getenv("DM_AAUDIO_LOW_LATENCY"), 1, 0, 1);
    int cb_ms = env_int(getenv("DM_AAUDIO_CALLBACK_MS"), 5, 5, 20);
    int periods = env_int(getenv("DM_AUDIO_PERIODS"), 4, 2, 8);
    int native = env_int(getenv("DM_AUDIO_NATIVE_RATE"), 0, 0, 1);
    int fade_ms = env_int(getenv("DM_AUDIO_FADE_MS"), 8, 0, 100);
    int vol = env_int(getenv("DM_AUDIO_VOLUME"), 100, 0, 400);
    uint32_t rate = (uint32_t)u->fmt.mSampleRate;
    ma_device_config c = ma_device_config_init(ma_device_type_playback);
    c.playback.format = is_float(u) ? ma_format_f32 : ma_format_s16;
    c.playback.channels = u->fmt.mChannelsPerFrame;
    c.playback.shareMode = ma_share_mode_shared;
    ma_device_id id; memset(&id, 0, sizeof id); id.aaudio = want;
    if (want && g_ctx.backend == ma_backend_aaudio) c.playback.pDeviceID = &id;
    c.sampleRate = native ? 0 : rate;
    c.periodSizeInFrames = u->frames_hint > 0 ? (ma_uint32)u->frames_hint : rate * (uint32_t)cb_ms / 1000u;
    c.periods = (ma_uint32)periods;
    c.performanceProfile = low_lat ? ma_performance_profile_low_latency : ma_performance_profile_conservative;
    c.noFixedSizedCallback = MA_TRUE;
    c.noPreSilencedOutputBuffer = MA_TRUE;
    c.noClip = MA_TRUE;
    c.resampling.algorithm = ma_resample_algorithm_linear;
    c.resampling.linear.lpfOrder = MA_MAX_FILTER_ORDER;
    c.dataCallback = on_data;
    c.notificationCallback = on_notify;
    c.pUserData = u;
    c.aaudio.usage = ma_aaudio_usage_game;
    c.aaudio.contentType = ma_aaudio_content_type_music;
    c.aaudio.allowSetBufferCapacity = MA_TRUE;
    c.aaudio.enableCompatibilityWorkarounds = MA_TRUE;
    c.opensl.streamType = ma_opensl_stream_type_media;
    u->fade_len = (uint32_t)(rate * (uint32_t)fade_ms / 1000u);
    u->fade_pos = 0; u->tail_pos = u->fade_len;
    u->gain = (float)vol / 100.0f;
    memset(u->last, 0, sizeof u->last);
    ma_result r = ma_device_init(&g_ctx, &c, &u->dev);
    if (r != MA_SUCCESS && c.playback.pDeviceID) {
        __android_log_print(ANDROID_LOG_WARN, MA_TAG, "miniaudio: device %d refused (%s), opening the system output", want, ma_result_description(r));
        c.playback.pDeviceID = NULL; atomic_store(&u->requested_device, 0); audio_route_fallback(&g_output_device, want);
        r = ma_device_init(&g_ctx, &c, &u->dev);
    }
    if (r != MA_SUCCESS) { __android_log_print(ANDROID_LOG_ERROR, MA_TAG, "[RED] miniaudio: cannot open the output (%s)", ma_result_description(r)); return (OSStatus)r; }
    u->dev_open = 1;
    ma_device *d = &u->dev;
    __android_log_print(ANDROID_LOG_INFO, MA_TAG, "miniaudio %s output: requested device %d, %s %u ch %u Hz; device %s %u ch %u Hz, period %u x %u frames%s",
        ma_get_backend_name(g_ctx.backend), want, ma_get_format_name(d->playback.format), d->playback.channels, d->sampleRate,
        ma_get_format_name(d->playback.internalFormat), d->playback.internalChannels, d->playback.internalSampleRate,
        d->playback.internalPeriodSizeInFrames, d->playback.internalPeriods,
        d->playback.converter.isPassthrough ? ", passthrough" : ", converted by miniaudio");
    r = ma_device_start(d);
    if (r != MA_SUCCESS) { dev_close(u); return (OSStatus)r; }
    return noErr;
}

OSStatus AudioOutputUnitStart(AudioUnit u) {
    pthread_mutex_lock(&u->op);
    if (u->dev_open && atomic_load(&u->requested_device) == atomic_load(&g_output_device) && !atomic_load(&u->failed)
        && ma_device_get_state(&u->dev) == ma_device_state_started && (!atomic_load(&u->held) || atomic_load(&u->sample_time) != u->stop_time)) {
        u->fade_pos = 0;
        atomic_store(&u->held, 0);
        pthread_mutex_unlock(&u->op);
        return noErr;
    }
    dev_close(u);
    atomic_store(&u->failed, 0); atomic_store(&u->held, 0); atomic_store(&u->held_frames, 0);
    OSStatus st = dev_open(u);
    pthread_mutex_unlock(&u->op);
    return st;
}
OSStatus AudioOutputUnitStop(AudioUnit u) {
    pthread_mutex_lock(&u->op);
    if (u->dev_open) {
        atomic_store(&u->held_frames, 0);
        u->tail_pos = 0;
        atomic_store(&u->held, 1);
        while (atomic_load(&u->in_cb)) sched_yield();
        u->stop_time = atomic_load(&u->sample_time);
    }
    pthread_mutex_unlock(&u->op);
    return noErr;
}
OSStatus AudioUnitUninitialize(AudioUnit u) { pthread_mutex_lock(&u->op); dev_close(u); pthread_mutex_unlock(&u->op); return noErr; }
OSStatus AudioComponentInstanceDispose(AudioComponentInstance u) {
    if (!u) return noErr;
    pthread_mutex_lock(&g_units_lock);
    for (struct dm_audio_unit **p = &g_units; *p; p = &(*p)->next) if (*p == u) { *p = u->next; break; }
    pthread_mutex_unlock(&g_units_lock);
    pthread_mutex_lock(&u->op); dev_close(u); pthread_mutex_unlock(&u->op);
    pthread_mutex_destroy(&u->op);
    free(u);
    return noErr;
}
