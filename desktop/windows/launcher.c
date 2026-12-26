/* MIA.exe: starts the bundled Python without a console window. The first start after installing can take
   half a minute while Windows checks the files, so a small window says that MIA is on its way. */
#include <windows.h>
#include <wchar.h>

static LRESULT CALLBACK wait_window(HWND w, UINT m, WPARAM p, LPARAM l) {
    if (m == WM_PAINT) {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(w, &ps);
        RECT r, t;
        GetClientRect(w, &r);
        int h = r.bottom, icon = h / 2;
        HICON i = LoadImageW(GetModuleHandleW(NULL), MAKEINTRESOURCEW(1), IMAGE_ICON, icon, icon, 0);
        DrawIconEx(dc, h / 4, h / 4, i, icon, icon, 0, NULL, DI_NORMAL);
        DestroyIcon(i);
        HFONT f = CreateFontW(-h / 6, 0, 0, 0, FW_SEMIBOLD, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
        HGDIOBJ old = SelectObject(dc, f);
        SetBkMode(dc, TRANSPARENT);
        SetTextColor(dc, RGB(0xE8, 0xE8, 0xE6));
        t = r;
        t.left = h;
        DrawTextW(dc, L"MIA is starting", -1, &t, DT_SINGLELINE | DT_VCENTER);
        SelectObject(dc, old);
        DeleteObject(f);
        EndPaint(w, &ps);
        return 0;
    }
    if (m == WM_CLOSE) return 0;
    return DefWindowProcW(w, m, p, l);
}

/* Shown after 1.5 seconds, gone when MIA's server is up, the program ended, or two minutes passed. */
static void wait_for_start(HANDLE process, const FILETIME *began) {
    static wchar_t ready[4096];
    if (GetEnvironmentVariableW(L"MIA_DATA", ready, 4000)) wcscat(ready, L"\\running.json");
    else {
        if (!GetEnvironmentVariableW(L"LOCALAPPDATA", ready, 4000)) return;
        wcscat(ready, L"\\MIA\\running.json");
    }
    HWND w = NULL;
    for (int i = 0; i < 1200; i++) {
        WIN32_FILE_ATTRIBUTE_DATA d;
        if (WaitForSingleObject(process, 0) == WAIT_OBJECT_0) break;
        if (GetFileAttributesExW(ready, GetFileExInfoStandard, &d) && CompareFileTime(&d.ftLastWriteTime, began) > 0) break;
        if (i == 15) {
            WNDCLASSW c = {0};
            c.lpfnWndProc = wait_window;
            c.hInstance = GetModuleHandleW(NULL);
            c.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_APPSTARTING);
            c.hIcon = LoadIconW(c.hInstance, MAKEINTRESOURCEW(1));
            c.hbrBackground = CreateSolidBrush(RGB(0x1B, 0x1D, 0x2A));
            c.lpszClassName = L"MIAStart";
            RegisterClassW(&c);
            HDC s = GetDC(NULL);
            int dpi = GetDeviceCaps(s, LOGPIXELSX), wide = 330 * dpi / 96, high = 112 * dpi / 96;
            ReleaseDC(NULL, s);
            w = CreateWindowExW(0, c.lpszClassName, L"MIA", WS_POPUP, (GetSystemMetrics(SM_CXSCREEN) - wide) / 2,
                                (GetSystemMetrics(SM_CYSCREEN) - high) / 2, wide, high, NULL, NULL, c.hInstance, NULL);
            if (w) ShowWindow(w, SW_SHOWNOACTIVATE);
        }
        MSG m;
        while (PeekMessageW(&m, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&m);
        Sleep(100);
    }
    if (w) DestroyWindow(w);
}

int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR args, int show) {
    static wchar_t self[4096], dir[4096], cmd[9000];
    (void)a; (void)b; (void)show;
    DWORD n = GetModuleFileNameW(NULL, self, 4096);
    if (!n || n >= 4096) return 1;
    wcscpy(dir, self);
    *wcsrchr(dir, L'\\') = 0;
    SetEnvironmentVariableW(L"MIA_EXE", self);
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    _snwprintf(cmd, 8999, L"\"%ls\\python\\pythonw.exe\" -s -E \"%ls\\app\\mia_start.py\" %ls", dir, dir, args ? args : L"");
    STARTUPINFOW si = {0};
    PROCESS_INFORMATION pi = {0};
    si.cb = sizeof si;
    FILETIME began;
    GetSystemTimeAsFileTime(&began);
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"MIA could not start because program files are missing. Install MIA again.", L"MIA", MB_ICONERROR);
        return 1;
    }
    CloseHandle(pi.hThread);
    wait_for_start(pi.hProcess, &began);
    CloseHandle(pi.hProcess);
    return 0;
}
