/* MIA.exe: starts the bundled Python without a console window. */
#include <windows.h>
#include <wchar.h>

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
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"MIA could not start because program files are missing. Install MIA again.", L"MIA", MB_ICONERROR);
        return 1;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
