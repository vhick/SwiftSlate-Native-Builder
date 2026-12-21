// The actual Win32 application. CPython runs inside this process.
// Resource 101 contains ordinary UTF-8 application source, not a command line.
#define WIN32_LEAN_AND_MEAN
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <wchar.h>
#include "runtime.h"

static int failed(const wchar_t *reason) {
#ifdef MANAGER
    fwprintf(stderr, L"SwiftSlate Manager: %ls\n", reason);
#else
    MessageBoxW(NULL, reason, L"SwiftSlate", MB_OK | MB_ICONERROR);
#endif
    return 1;
}

typedef void (__cdecl *SetName)(const wchar_t *);
typedef void (__cdecl *Init)(int);
typedef void (__cdecl *SetArgs)(int, wchar_t **, int);
typedef int (__cdecl *RunCode)(const char *, void *);
typedef int (__cdecl *Finish)(void);
static wchar_t exe[32768], path[32768], root[32768];

static int application(void) {
    DWORD count = GetModuleFileNameW(NULL, exe, 32768);
    if (!count || count >= 32768 || !wcschr(exe, L'\\') || wcschr(exe, L';'))
        return failed(L"Choose a shorter path without semicolons.");
    wcscpy_s(root, 32768, exe);
    *wcsrchr(root, L'\\') = 0;
    if (!SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32 | LOAD_LIBRARY_SEARCH_USER_DIRS)
            || !SetCurrentDirectoryW(root))
        return failed(L"Could not isolate the application directory.");
    if (swprintf_s(path, 32768, L"%ls\\Runtime", root) < 0 ||
            !AddDllDirectory(path) || wcscat_s(path, 32768, PY_DLL) != 0)
        return failed(L"Cannot find the adjacent Runtime directory.");
    HMODULE py = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!py) return failed(L"Runtime is missing or damaged. Extract the entire verified ZIP.");
    SetName setname = (SetName)GetProcAddress(py,"Py_SetProgramName");
    Init init = (Init)GetProcAddress(py,"Py_InitializeEx");
    SetArgs setargs = (SetArgs)GetProcAddress(py,"PySys_SetArgvEx");
    RunCode run = (RunCode)GetProcAddress(py,"PyRun_SimpleStringFlags");
    Finish finish = (Finish)GetProcAddress(py,"Py_FinalizeEx");
    int *isolated = (int *)GetProcAddress(py, "Py_IsolatedFlag");
    int *nopyc = (int *)GetProcAddress(py, "Py_DontWriteBytecodeFlag");
    if (!setname || !init || !setargs || !run || !finish || !isolated || !nopyc)
        return failed(L"Incompatible embedded Python API.");
    HRSRC resource = FindResourceW(NULL, MAKEINTRESOURCEW(101), RT_RCDATA);
    DWORD size = resource ? SizeofResource(NULL, resource) : 0;
    const char *source = size ? (const char *)LockResource(LoadResource(NULL,resource)) : NULL;
    if (!source || source[size-1] != 0) return failed(L"Invalid embedded application.");
    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv || !argc) return failed(L"Invalid command line.");
    *isolated = 1;
    *nopyc = 1;
    setname(exe);
    init(0);
    setargs(argc, argv, 0);
    int rc = run(source, NULL);
    if (finish() < 0) rc = -1;
    LocalFree(argv);
    return rc ? failed(L"Application error. Check Data permissions and Runtime integrity.") : 0;
}
#ifdef MANAGER
int wmain(void) { return application(); }
#else
int WINAPI wWinMain(HINSTANCE h, HINSTANCE prev, PWSTR cmd, int show) {
    (void)h; (void)prev; (void)cmd; (void)show;
    return application();
}
#endif
