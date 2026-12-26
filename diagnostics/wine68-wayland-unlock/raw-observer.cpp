// Hosted-only synthetic Win32 observer. No synthesized Windows input.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <windowsx.h>
#include <ole2.h>
#include <stdio.h>
#include <string.h>

static HWND window;
static bool captured, tracking;
static const RECT source = {30, 130, 135, 230}, target = {310, 130, 415, 230};
static const char token[] = "CaskPort:ole:0617";

// Do not re-enter USER from a closing window or when GetMessage has failed.
static void marker(const char *name, unsigned msg = 0, long detail = 0)
{
    printf("%s %lu 0 %u 0 0 %ld 0\n", name, GetTickCount(), msg, detail);
    fflush(stdout);
}

static unsigned keys()
{
    unsigned bits = 0;
    if (GetAsyncKeyState(VK_LBUTTON) < 0) bits |= MK_LBUTTON;
    if (GetAsyncKeyState(VK_RBUTTON) < 0) bits |= MK_RBUTTON;
    if (GetAsyncKeyState(VK_MBUTTON) < 0) bits |= MK_MBUTTON;
    if (GetAsyncKeyState(VK_XBUTTON1) < 0) bits |= MK_XBUTTON1;
    if (GetAsyncKeyState(VK_XBUTTON2) < 0) bits |= MK_XBUTTON2;
    return bits;
}

static void emit(const char *name, unsigned mask = 0, POINT pt = {0, 0}, long value = 0)
{
    printf("%s %lu %u %u %ld %ld %ld %d\n", name, GetTickCount(), keys(), mask,
           pt.x, pt.y, value, GetCapture() == window);
    fflush(stdout);
}

// Process-lifetime objects. Only CF_TEXT/HGLOBAL is part of this fixture.
#define IDENTITY(Type) \
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void **out) override \
    { \
        *out = nullptr; \
        if (iid != IID_IUnknown && iid != IID_##Type) return E_NOINTERFACE; \
        *out = static_cast<Type *>(this); \
        AddRef(); \
        return S_OK; \
    } \
    ULONG STDMETHODCALLTYPE AddRef() override { return 2; } \
    ULONG STDMETHODCALLTYPE Release() override { return 1; }

struct Payload final : IDataObject
{
    IDENTITY(IDataObject)
    HRESULT STDMETHODCALLTYPE QueryGetData(FORMATETC *f) override
    {
        return f->cfFormat == CF_TEXT && f->dwAspect == DVASPECT_CONTENT &&
               f->lindex == -1 && (f->tymed & TYMED_HGLOBAL) ? S_OK : DV_E_FORMATETC;
    }
    HRESULT STDMETHODCALLTYPE GetData(FORMATETC *f, STGMEDIUM *m) override
    {
        if (QueryGetData(f) != S_OK) return DV_E_FORMATETC;
        HGLOBAL mem = GlobalAlloc(GMEM_MOVEABLE, sizeof(token));
        void *p = mem ? GlobalLock(mem) : nullptr;
        if (!p) { if (mem) GlobalFree(mem); return E_OUTOFMEMORY; }
        memcpy(p, token, sizeof(token));
        GlobalUnlock(mem);
        m->tymed = TYMED_HGLOBAL;
        m->hGlobal = mem;
        m->pUnkForRelease = nullptr;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetDataHere(FORMATETC *, STGMEDIUM *) override
    { return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE GetCanonicalFormatEtc(FORMATETC *, FORMATETC *) override
    { return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE SetData(FORMATETC *, STGMEDIUM *, BOOL) override
    { return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE EnumFormatEtc(DWORD, IEnumFORMATETC **) override
    { return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE DAdvise(FORMATETC *, DWORD, IAdviseSink *, DWORD *) override
    { return OLE_E_ADVISENOTSUPPORTED; }
    HRESULT STDMETHODCALLTYPE DUnadvise(DWORD) override { return OLE_E_ADVISENOTSUPPORTED; }
    HRESULT STDMETHODCALLTYPE EnumDAdvise(IEnumSTATDATA **) override
    { return OLE_E_ADVISENOTSUPPORTED; }
};
static Payload payload;

struct Origin final : IDropSource
{
    IDENTITY(IDropSource)
    HRESULT STDMETHODCALLTYPE QueryContinueDrag(BOOL esc, DWORD state) override
    {
        if (esc) return DRAGDROP_S_CANCEL;
        return state & MK_LBUTTON ? S_OK : DRAGDROP_S_DROP;
    }
    HRESULT STDMETHODCALLTYPE GiveFeedback(DWORD) override
    { return DRAGDROP_S_USEDEFAULTCURSORS; }
};
static Origin origin;

struct Destination final : IDropTarget
{
    IDENTITY(IDropTarget)
    HRESULT STDMETHODCALLTYPE DragEnter(IDataObject *, DWORD state, POINTL p, DWORD *e) override
    { emit("enter"); return DragOver(state, p, e); }
    HRESULT STDMETHODCALLTYPE DragOver(DWORD state, POINTL p, DWORD *e) override
    {
        POINT q = {p.x, p.y};
        ScreenToClient(window, &q);
        *e &= PtInRect(&target, q) ? DROPEFFECT_COPY : DROPEFFECT_NONE;
        emit("over", state, q, *e);
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE DragLeave() override { emit("leave"); return S_OK; }
    HRESULT STDMETHODCALLTYPE Drop(IDataObject *object, DWORD state, POINTL p, DWORD *e) override
    {
        POINT q = {p.x, p.y};
        ScreenToClient(window, &q);
        FORMATETC f = {CF_TEXT, nullptr, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
        STGMEDIUM m = {};
        bool valid = false;
        if (PtInRect(&target, q) && object->GetData(&f, &m) == S_OK)
        {
            if (m.tymed == TYMED_HGLOBAL && GlobalSize(m.hGlobal) >= sizeof(token))
            {
                void *contents = GlobalLock(m.hGlobal);
                valid = contents && !memcmp(contents, token, sizeof(token));
                if (contents) GlobalUnlock(m.hGlobal);
            }
            ReleaseStgMedium(&m);
        }
        *e &= valid ? DROPEFFECT_COPY : DROPEFFECT_NONE;
        emit(valid ? "payload" : "bad_payload", state, q, *e);
        return valid ? S_OK : E_FAIL;
    }
};
static Destination destination;

static LRESULT CALLBACK proc(HWND h, UINT msg, WPARAM wp, LPARAM lp)
{
    POINT q = {GET_X_LPARAM(lp), GET_Y_LPARAM(lp)};
    const unsigned mask = LOWORD(wp);
    switch (msg)
    {
    case WM_TIMER:
    {
        static bool first = true;
        if (first) { marker("timer"); first = false; }
        POINT cursor, offset = {};
        RECT r;
        emit("foreground", 0, {GetForegroundWindow() == h, GetActiveWindow() == h}, GetFocus() == h);
        if (!GetCursorPos(&cursor) || !GetWindowRect(h, &r) || !ClientToScreen(h, &offset))
            return 0;
        auto hit = DefWindowProcW(h, WM_NCHITTEST, 0, MAKELPARAM(cursor.x, cursor.y));
        emit("tick", GetDoubleClickTime(), {offset.x - r.left, offset.y - r.top}, hit);
#ifndef PUMP_STARTUP_ONLY
        RECT client;
        if (!GetClientRect(h, &client)) return 0;
        emit("outer", r.right-r.left, {r.left,r.top}, r.bottom-r.top);
        emit("client", client.right-client.left, offset, client.bottom-client.top);
        if (ScreenToClient(h, &cursor)) emit("cursor", 0, cursor);
#endif
        return 0;
    }
#ifndef PUMP_STARTUP_ONLY
    case WM_INPUT:
    {
        RAWINPUT raw = {};
        UINT size = sizeof(raw);
        if (GetRawInputData((HRAWINPUT)lp, RID_INPUT, &raw, &size, sizeof(RAWINPUTHEADER)) == (UINT)-1 ||
            raw.header.dwType != RIM_TYPEMOUSE || size < sizeof(RAWINPUT))
            marker("raw_error");
        else
            emit("raw", raw.data.mouse.usFlags, {raw.data.mouse.lLastX,raw.data.mouse.lLastY},
                 raw.data.mouse.usButtonFlags);
        break; /* DefWindowProc releases foreground raw input. */
    }
#endif
    case WM_NCLBUTTONDOWN: emit("nc", 0, q, wp); break;
    case WM_NCLBUTTONDBLCLK: emit("nc2", 0, q, wp); break;
    case WM_MOUSEMOVE:
        if (!tracking)
        {
            TRACKMOUSEEVENT t = {sizeof(t), TME_LEAVE, h, 0};
            tracking = TrackMouseEvent(&t);
        }
        emit("move", mask, q);
        return 0;
    case WM_MOUSELEAVE: tracking = false; emit("exit"); return 0;
    case WM_CAPTURECHANGED: captured = false; emit("lost"); return 0;
    case WM_LBUTTONDOWN:
        emit("Ld", mask, q);
        if (PtInRect(&source, q))
        {
            DWORD effect = 0;
            emit("start");
            HRESULT hr = DoDragDrop(&payload, &origin, DROPEFFECT_COPY, &effect);
            emit("end", effect, q, hr);
        }
        else if (q.y >= 130)
        {
            SetCapture(h);
            captured = GetCapture() == h;
            emit("grab", mask, q);
        }
        return 0;
    case WM_LBUTTONUP:
        emit("Lu", mask, q);
        if (captured) ReleaseCapture();
        return 0;
    case WM_LBUTTONDBLCLK: emit("L2", mask, q); return 0;
    case WM_RBUTTONDOWN: emit("Rd", mask, q); break;
    case WM_RBUTTONUP: emit("Ru", mask, q); break;
    case WM_RBUTTONDBLCLK: emit("R2", mask, q); break;
    case WM_CONTEXTMENU: emit("menu", 0, q); return 0;
    case WM_MBUTTONDOWN: emit("Md", mask, q); return 0;
    case WM_MBUTTONUP: emit("Mu", mask, q); return 0;
    case WM_MBUTTONDBLCLK: emit("M2", mask, q); return 0;
    case WM_XBUTTONDOWN: emit(HIWORD(wp) == XBUTTON1 ? "Xd" : "Yd", mask, q); return TRUE;
    case WM_XBUTTONUP: emit(HIWORD(wp) == XBUTTON1 ? "Xu" : "Yu", mask, q); return TRUE;
    case WM_MOUSEWHEEL: emit("wheel", mask, q, GET_WHEEL_DELTA_WPARAM(wp)); return 0;
    case WM_MOUSEHWHEEL: emit("hwheel", mask, q, GET_WHEEL_DELTA_WPARAM(wp)); return 0;
    case WM_PAINT:
    {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(h, &ps);
        FrameRect(dc, &source, GetSysColorBrush(COLOR_WINDOWTEXT));
        FrameRect(dc, &target, GetSysColorBrush(COLOR_WINDOWTEXT));
        TextOutA(dc, 42, 162, "OLE source", 10);
        TextOutA(dc, 322, 162, "OLE target", 10);
        EndPaint(h, &ps);
        return 0;
    }
    case WM_CLOSE: marker("close"); break;
    case WM_DESTROY: marker("destroy"); PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(h, msg, wp, lp);
}

int main()
{
    marker("entry", GetCurrentThreadId(), sizeof(void *) * 8);
    if (FAILED(OleInitialize(nullptr))) return 1;
    WNDCLASSW c = {};
    c.style = CS_DBLCLKS;
    c.lpfnWndProc = proc;
    c.hInstance = GetModuleHandleW(nullptr);
    c.hbrBackground = GetSysColorBrush(COLOR_WINDOW);
    c.hCursor = LoadCursorW(nullptr, MAKEINTRESOURCEW(32512));
    c.lpszClassName = L"CaskMouseObserver";
    if (!RegisterClassW(&c)) return 2;
    window = CreateWindowExW(0, c.lpszClassName, L"CaskMouseObserver", WS_OVERLAPPEDWINDOW,
                             CW_USEDEFAULT, CW_USEDEFAULT, 500, 340, nullptr, nullptr,
                             c.hInstance, nullptr);
    if (!window || FAILED(RegisterDragDrop(window, &destination))) return 3;
#ifndef PUMP_STARTUP_ONLY
    RAWINPUTDEVICE raw_device = {0x01, 0x02, 0, window};
    if (!RegisterRawInputDevices(&raw_device, 1, sizeof(raw_device))) return 5;
    RAWINPUTDEVICE devices[16] = {};
    UINT count_devices = 16;
    if (GetRegisteredRawInputDevices(devices, &count_devices, sizeof(devices[0])) == (UINT)-1)
        return 6;
    unsigned matched = 0;
    for (UINT i = 0; i < count_devices; ++i)
        if (devices[i].usUsagePage == 1 && devices[i].usUsage == 2 &&
            devices[i].dwFlags == 0 && devices[i].hwndTarget == window) ++matched;
    if (matched != 1) return 7;
    marker("registered", matched, count_devices);
#endif
    ShowWindow(window, SW_SHOWNORMAL);
    UpdateWindow(window);
    const DWORD tid = GetCurrentThreadId();
    fprintf(stderr, "M12_ARM %04lx\n", tid);
    fflush(stderr);
    if (!SetTimer(window, 1, 50, nullptr)) return 4;
    emit("ready", 0, {GetSystemMetrics(SM_CXDOUBLECLK), GetSystemMetrics(SM_CYDOUBLECLK)},
         sizeof(void *) * 8);
    MSG msg = {};
    BOOL status;
    unsigned count = 0;
    marker("pump", GetCurrentProcessId(), GetCurrentThreadId());
    DWORD error;
    for (;;)
    {
        if (!count)
        {
            fprintf(stderr, "M12_FIRST %04lx\n", tid);
            fflush(stderr);
            SetLastError(0x5a17d00d);
        }
        status = GetMessageW(&msg, nullptr, 0, 0);
        error = GetLastError();
        if (!count)
        {
            fprintf(stderr, "M12_END %04lx\n", tid);
            fflush(stderr);
            marker("first_result", static_cast<unsigned>(status), static_cast<long>(error));
        }
        if (status <= 0) break;
        if (count++ < 12) marker("message", msg.message);
#ifdef PUMP_STARTUP_ONLY
        if (count > 80) { marker("bounded_exit"); break; }
#endif
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    // Never merge GetMessage error and WM_QUIT into an apparent clean exit.
    if (status < 0)
    {
        marker("pump_error", 0, static_cast<long>(error));
    }
    else if (!status) marker("quit", msg.message, static_cast<long>(msg.wParam));
    RevokeDragDrop(window);
    OleUninitialize();
    marker("return", 0, status < 0 ? 5 : 0);
    return status < 0 ? 5 : 0;
}

