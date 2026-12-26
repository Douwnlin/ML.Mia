/* closer.exe <install folder>: used by the installer. Asks MIA to close, waits, then ends whatever still
   runs from the install folder. Touches no other program. Exit code 0: nothing of MIA is running. */
#include <windows.h>
#include <tlhelp32.h>
#include <shellapi.h>
#include <wchar.h>

static int each(const wchar_t *folder, int end) {
    int found = 0;
    size_t n = wcslen(folder);
    PROCESSENTRY32W e;
    e.dwSize = sizeof e;
    HANDLE all = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (all == INVALID_HANDLE_VALUE) return 0;
    for (BOOL ok = Process32FirstW(all, &e); ok; ok = Process32NextW(all, &e)) {
        if (_wcsicmp(e.szExeFile, L"pythonw.exe") && _wcsicmp(e.szExeFile, L"python.exe") && _wcsicmp(e.szExeFile, L"MIA.exe")) continue;
        HANDLE p = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE | SYNCHRONIZE, FALSE, e.th32ProcessID);
        if (!p) continue;
        static wchar_t path[4096];
        DWORD size = 4096;
        if (QueryFullProcessImageNameW(p, 0, path, &size) && size > n && !_wcsnicmp(path, folder, n) && path[n] == L'\\') {
            found++;
            if (end) {
                TerminateProcess(p, 1);
                WaitForSingleObject(p, 3000);
            }
        }
        CloseHandle(p);
    }
    CloseHandle(all);
    return found;
}

int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR args, int show) {
    (void)a; (void)b; (void)args; (void)show;
    int count = 0;
    static wchar_t file[4096];
    wchar_t **v = CommandLineToArgvW(GetCommandLineW(), &count);
    if (!v || count < 2 || wcslen(v[1]) < 4) return 2;
    if (!each(v[1], 0)) return 0;
    if (count > 2 && !wcscmp(v[2], L"/check")) return 1;
    if (GetEnvironmentVariableW(L"LOCALAPPDATA", file, 4000)) {
        wcscat(file, L"\\MIA\\close");
        HANDLE f = CreateFileW(file, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL);
        if (f != INVALID_HANDLE_VALUE) CloseHandle(f);
    }
    for (int i = 0; i < 60 && each(v[1], 0); i++) Sleep(250);
    for (int i = 0; i < 5 && each(v[1], 1); i++) Sleep(400);
    DeleteFileW(file);
    return each(v[1], 0) ? 1 : 0;
}
