/* Synthetic hosted Wine RTSP oracle. Follow mfmediaengine.c test idioms. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <objbase.h>
#include <oleauto.h>
#include <mfapi.h>
#include <mfidl.h>
/* Instantiate the Wine-generated Media Engine GUIDs missing from MinGW v11. */
#include <initguid.h>
#include "mfmediaengine.h"
#include <dxgiformat.h>
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct notify
{
    IMFMediaEngineNotify iface;
    LONG refs, failed, in_play, startup_waiting;
    HANDLE ready;
};

static HRESULT WINAPI query(IMFMediaEngineNotify *iface, REFIID iid, void **out)
{
    if (!out) return E_POINTER;
    *out = NULL;
    if (!IsEqualIID(iid, &IID_IUnknown) && !IsEqualIID(iid, &IID_IMFMediaEngineNotify))
        return E_NOINTERFACE;
    *out = iface;
    IMFMediaEngineNotify_AddRef(iface);
    return S_OK;
}

static ULONG WINAPI addref(IMFMediaEngineNotify *iface)
{
    return InterlockedIncrement(&CONTAINING_RECORD(iface, struct notify, iface)->refs);
}

static ULONG WINAPI release(IMFMediaEngineNotify *iface)
{
    struct notify *n = CONTAINING_RECORD(iface, struct notify, iface);
    ULONG refs = InterlockedDecrement(&n->refs);

    if (!refs)
    {
        CloseHandle(n->ready);
        free(n);
    }
    return refs;
}

static HRESULT WINAPI event_notify(IMFMediaEngineNotify *iface, DWORD event, DWORD_PTR p1, DWORD p2)
{
    struct notify *n = CONTAINING_RECORD(iface, struct notify, iface);
    (void)p1;
    (void)p2;

    if (event == MF_MEDIA_ENGINE_EVENT_WAITING && InterlockedCompareExchange(&n->in_play, 0, 0))
        InterlockedIncrement(&n->startup_waiting);
    if (event == MF_MEDIA_ENGINE_EVENT_ERROR)
        InterlockedExchange(&n->failed, 1);
    if (event == MF_MEDIA_ENGINE_EVENT_CANPLAY || event == MF_MEDIA_ENGINE_EVENT_ERROR)
        SetEvent(n->ready);
    return S_OK;
}

/* Wine headers historically expect a non-const vtable pointer. */
static IMFMediaEngineNotifyVtbl notify_vtbl = {query, addref, release, event_notify};

/* The stall fixture is opt-in and accepts only our one local TCP mount. */
static BOOL stall_guest_url(const char *uri)
{
    static const char prefix[] = "rtspt://127.0.0.1:";
    const char *p;
    unsigned port = 0, digits = 0;

    if (strncmp(uri, prefix, sizeof(prefix) - 1)) return FALSE;
    p = uri + sizeof(prefix) - 1;
    if (*p < '1' || *p > '9') return FALSE;
    while (*p >= '0' && *p <= '9')
    {
        if (++digits > 5) return FALSE;
        port = port * 10 + *p++ - '0';
    }
    return port <= 65535 && !strcmp(p, "/live");
}

static void stall_guest_poll(IMFMediaEngine *engine, struct notify *n, ULONGLONG start)
{
    unsigned seq = 0;
    ULONGLONG ms;
    LONGLONG pts;
    HRESULT hr;

    if (puts("RTSP_GUEST_READY v=1 instance=1 play=1 live=1 startup_waiting=0") == EOF
            || fflush(stdout)) return;
    for (;;)
    {
        if (GetTickCount64() - start >= 55000)
        {
            puts("RTSP_GUEST_ERROR stage=deadline");
            break;
        }
        if (InterlockedCompareExchange(&n->failed, 0, 0))
        {
            puts("RTSP_GUEST_ERROR stage=media");
            break;
        }
        pts = INT64_MIN;
        hr = IMFMediaEngine_OnVideoStreamTick(engine, &pts);
        ms = GetTickCount64() - start;
        if (InterlockedCompareExchange(&n->failed, 0, 0))
        {
            puts("RTSP_GUEST_ERROR stage=media");
            break;
        }
        if (ms >= 55000 || ++seq > 700)
        {
            puts("RTSP_GUEST_ERROR stage=deadline");
            break;
        }
        if (hr == S_OK && pts != INT64_MIN)
        {
            if (printf("RTSP_GUEST_TICK seq=%u ms=%" PRIu64 " status=sample pts=%" PRId64 "\n",
                       seq, (uint64_t)ms, (int64_t)pts) < 0) return;
        }
        else if (hr == S_FALSE)
        {
            if (printf("RTSP_GUEST_TICK seq=%u ms=%" PRIu64 " status=empty pts=none\n",
                       seq, (uint64_t)ms) < 0) return;
        }
        else
        {
            puts("RTSP_GUEST_ERROR stage=poll");
            break;
        }
        if (fflush(stdout)) return;
        Sleep(80);
    }
    fflush(stdout);
}

int main(int argc, char **argv)
{
    struct notify *n = NULL;
    IMFAttributes *attributes = NULL;
    IMFMediaEngineClassFactory *factory = NULL;
    IMFMediaEngine *engine = NULL;
    IMFMediaEngineEx *extended = NULL;
    WCHAR wide[MAX_PATH * 2];
    BSTR url = NULL;
    LONGLONG pts, previous = 0;
    ULONGLONG start, guest_started = 0;
    unsigned samples = 0;
    BOOL live, stall = FALSE, guest_entered = FALSE, co_started = FALSE, mf_started = FALSE;
    DWORD flags = 0;
    LONG waiting;
    double duration;
    HRESULT hr = E_FAIL;
    const char *stage = "arguments";
    int ret = 2;

    if (argc != 3) goto done;
    stall = !strcmp(argv[1], "stall-live");
    if (!stall && strcmp(argv[1], "live") && strcmp(argv[1], "finite")) goto done;
    if (stall && !stall_guest_url(argv[2])) goto done;
    live = stall || !strcmp(argv[1], "live");
    if (live && strncmp(argv[2], "rtsp://127.0.0.1:", 17)
             && strncmp(argv[2], "rtspt://127.0.0.1:", 18)
             && strncmp(argv[2], "rtspu://127.0.0.1:", 18)) goto done;
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, argv[2], -1, wide, sizeof(wide) / sizeof(*wide)))
        goto done;
    if (stall) guest_started = GetTickCount64();
    stage = "setup";
    if (!(url = SysAllocString(wide)) || !(n = calloc(1, sizeof(*n)))) goto done;
    if (!(n->ready = CreateEventW(NULL, TRUE, FALSE, NULL)))
    {
        free(n);
        n = NULL;
        goto done;
    }
    n->iface.lpVtbl = &notify_vtbl;
    n->refs = 1;

    if (FAILED(hr = CoInitializeEx(NULL, COINIT_MULTITHREADED))) goto done;
    co_started = TRUE;
    if (FAILED(hr = MFStartup(MF_VERSION, MFSTARTUP_FULL))) goto done;
    mf_started = TRUE;
    if (FAILED(hr = CoCreateInstance(&CLSID_MFMediaEngineClassFactory, NULL, CLSCTX_INPROC_SERVER,
            &IID_IMFMediaEngineClassFactory, (void **)&factory))) goto done;
    if (FAILED(hr = MFCreateAttributes(&attributes, 2))) goto done;
    if (FAILED(hr = IMFAttributes_SetUnknown(attributes, &MF_MEDIA_ENGINE_CALLBACK, (IUnknown *)&n->iface))) goto done;
    if (FAILED(hr = IMFAttributes_SetUINT32(attributes, &MF_MEDIA_ENGINE_VIDEO_OUTPUT_FORMAT, DXGI_FORMAT_B8G8R8A8_UNORM)))
        goto done;
    if (FAILED(hr = IMFMediaEngineClassFactory_CreateInstance(factory, 0, attributes, &engine))) goto done;
    if (FAILED(hr = IMFMediaEngine_QueryInterface(engine, &IID_IMFMediaEngineEx, (void **)&extended))) goto done;

    stage = "source";
    if (FAILED(hr = IMFMediaEngine_SetSource(engine, url))) goto done;
    if (WaitForSingleObject(n->ready, 20000) != WAIT_OBJECT_0 || InterlockedCompareExchange(&n->failed, 0, 0)) goto done;
    stage = "source-characteristics";
    if (FAILED(hr = IMFMediaEngineEx_GetResourceCharacteristics(extended, &flags))) goto done;
    duration = IMFMediaEngine_GetDuration(engine);
    if (!IMFMediaEngine_HasVideo(engine) || (live ? !isinf(duration) || duration <= 0
                                                : !isfinite(duration) || duration <= 0)) goto done;

    stage = "play";
    InterlockedExchange(&n->in_play, 1);
    hr = IMFMediaEngine_Play(engine);
    InterlockedExchange(&n->in_play, 0);
    if (FAILED(hr)) goto done;
    waiting = InterlockedCompareExchange(&n->startup_waiting, 0, 0);

    if (stall)
    {
        guest_entered = TRUE;
        if (!(flags & MFMEDIASOURCE_IS_LIVE) || waiting != 0)
            puts("RTSP_GUEST_ERROR stage=startup");
        else
            stall_guest_poll(engine, n, guest_started);
        /* Only the independent host can certify a controlled recovery. */
        fflush(stdout);
        goto done;
    }

    /* The frame sink returns decoded sample PTS on S_OK. S_FALSE,
       repeated PTS, the initial event and elapsed wall time never count. */
    stage = "advancing-frames";
    start = GetTickCount64();
    while (GetTickCount64() - start < 10000 && samples < 4
            && !InterlockedCompareExchange(&n->failed, 0, 0))
    {
        hr = IMFMediaEngine_OnVideoStreamTick(engine, &pts);
        if (FAILED(hr)) goto done;
        if (hr == S_OK && (!samples || pts > previous))
        {
            previous = pts;
            ++samples;
        }
        Sleep(20);
    }
    if (samples < 4 || InterlockedCompareExchange(&n->failed, 0, 0)) goto done;

    /* Keep behavior assertions after the active frame check: red needs
       actual streaming, never a silent timeout or missing decoder. */
    printf("RTSP_FIXTURE mode=%s live=%u startup_waiting=%ld advancing_frames=%u\n",
            live ? "live" : "finite", (unsigned)(!!(flags & MFMEDIASOURCE_IS_LIVE)), (long)waiting, samples);
    stage = "parity";
    if (!!(flags & MFMEDIASOURCE_IS_LIVE) != live || (live ? waiting != 0 : waiting < 1))
    {
        ret = 1;
        goto done;
    }
    ret = 0;

done:
    if (engine) IMFMediaEngine_Shutdown(engine);
    if (extended) IMFMediaEngineEx_Release(extended);
    if (engine) IMFMediaEngine_Release(engine);
    if (attributes) IMFAttributes_Release(attributes);
    if (factory) IMFMediaEngineClassFactory_Release(factory);
    if (n) IMFMediaEngineNotify_Release(&n->iface);
    SysFreeString(url);
    if (mf_started) MFShutdown();
    if (co_started) CoUninitialize();
    if (stall && !guest_entered)
    {
        printf("RTSP_GUEST_ERROR stage=%s\n", stage);
        fflush(stdout);
    }
    else if (!stall && ret)
        fprintf(stderr, "RTSP_FIXTURE_%s stage=%s hr=%#lx\n", ret == 1 ? "FAIL" : "UNVERIFIED", stage, (long)hr);
    return ret;
}
