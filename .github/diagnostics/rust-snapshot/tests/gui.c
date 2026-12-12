#include <windows.h>
int main(void) {
    HWND w = CreateWindowW(L"STATIC",L"",WS_POPUP|WS_VISIBLE|SS_NOTIFY,0,0,1280,720,NULL,NULL,NULL,NULL);
    if (!w) return 2;
    HDC dc = GetDC(w);
    RECT r = {0,0,1280,720};
    HBRUSH b = CreateSolidBrush(RGB(201,37,143));
    for (int i=0; i<600; ++i) {
        MSG m;
        while (PeekMessageW(&m,NULL,0,0,PM_REMOVE)) {
            if (m.message==WM_LBUTTONDOWN && LOWORD(m.lParam)>450 && LOWORD(m.lParam)<550 &&
                GetPixel(dc,500,400)==RGB(201,37,143)) return 0;
            DispatchMessageW(&m);
        }
        FillRect(dc,&r,b);
        GdiFlush();
        Sleep(50);
    }
    return 3;
}
