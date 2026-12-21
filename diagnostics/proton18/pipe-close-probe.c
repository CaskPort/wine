#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winternl.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define LIMIT_MS 8000
#define PENDING ((NTSTATUS)0x103)
#define FILE_OPEN_OPTION 1
#define FILE_SYNCHRONOUS_IO_NONALERT_OPTION 0x20
#define CASE_INSENSITIVE_ATTR 0x40
#define DIRECTORY_INFORMATION_CLASS ((FILE_INFORMATION_CLASS)1)

typedef NTSTATUS (NTAPI *query_directory_fn)(HANDLE, HANDLE, PVOID, PVOID, PIO_STATUS_BLOCK,
    PVOID, ULONG, FILE_INFORMATION_CLASS, BOOLEAN, PUNICODE_STRING, BOOLEAN);
typedef NTSTATUS (NTAPI *create_file_fn)(PHANDLE, ACCESS_MASK, POBJECT_ATTRIBUTES, PIO_STATUS_BLOCK,
    PLARGE_INTEGER, ULONG, ULONG, ULONG, ULONG, PVOID, ULONG);

struct directory_entry {
    ULONG next_offset, index;
    LARGE_INTEGER created, accessed, written, changed, eof, allocation;
    ULONG attributes, name_bytes;
    WCHAR filename[1];
};

_Static_assert(offsetof(struct directory_entry, filename) == 64, "FileDirectoryInformation ABI");
_Static_assert(sizeof(WCHAR) == 2, "Windows UTF-16 character width");

struct sample {
    NTSTATUS status;
    ULONG_PTR bytes;
    size_t chars;
    WCHAR name[512];
};

static query_directory_fn query;
static create_file_fn open_nt;

static struct sample read_one(HANDLE dir, BOOLEAN restart)
{
    union { LARGE_INTEGER alignment; BYTE bytes[4096]; struct directory_entry entry; } buffer;
    struct sample out = {0};
    IO_STATUS_BLOCK io = {0};
    size_t offset = offsetof(struct directory_entry, filename);
    out.status = query(dir, NULL, NULL, NULL, &io, &buffer, sizeof(buffer),
                       DIRECTORY_INFORMATION_CLASS, TRUE, NULL, restart);
    if (out.status) return out;
    out.bytes = io.Information;
    if (out.bytes < offset || out.bytes > sizeof(buffer) || buffer.entry.next_offset ||
        !buffer.entry.name_bytes || buffer.entry.name_bytes % sizeof(WCHAR) ||
        buffer.entry.name_bytes > out.bytes - offset ||
        buffer.entry.name_bytes > sizeof(out.name)) return out;
    out.chars = buffer.entry.name_bytes / sizeof(WCHAR);
    memcpy(out.name, buffer.bytes + offset, buffer.entry.name_bytes);
    return out;
}

static int same(const struct sample *a, const struct sample *b)
{
    return a->chars && a->chars == b->chars && !wmemcmp(a->name, b->name, a->chars);
}

static HANDLE open_directory(int inherit)
{
    WCHAR path[] = L"\\Device\\NamedPipe\\";
    UNICODE_STRING name = {(USHORT)(sizeof(path)-sizeof(WCHAR)), sizeof(path), path};
    OBJECT_ATTRIBUTES attrs = {.Length = sizeof(attrs), .ObjectName = &name, .Attributes = CASE_INSENSITIVE_ATTR};
    IO_STATUS_BLOCK io = {0};
    HANDLE dir = NULL;
    NTSTATUS st = open_nt(&dir, FILE_LIST_DIRECTORY | SYNCHRONIZE, &attrs, &io, NULL, 0,
                          FILE_SHARE_READ | FILE_SHARE_WRITE, FILE_OPEN_OPTION,
                          FILE_SYNCHRONOUS_IO_NONALERT_OPTION, NULL, 0);
    printf("open_directory status=%08lx\n", (unsigned long)st);
    if (st) return NULL;
    if (inherit && !SetHandleInformation(dir, HANDLE_FLAG_INHERIT, HANDLE_FLAG_INHERIT)) {
        CloseHandle(dir);
        return NULL;
    }
    return dir;
}

static int alias_control(void)
{
    HANDLE dir = open_directory(0), other = NULL;
    int rc = 2;
    struct sample first, second, restart, after, repeat_first, repeat_second;
    if (!dir) return rc;
    first = read_one(dir, TRUE);
    second = read_one(dir, FALSE);
    if (!first.chars || !second.chars || same(&first, &second)) goto done;
    restart = read_one(dir, TRUE);
    if (!same(&first, &restart)) goto done;
    if (!DuplicateHandle(GetCurrentProcess(), dir, GetCurrentProcess(), &other,
                         0, FALSE, DUPLICATE_SAME_ACCESS)) goto done;
    if (!CloseHandle(other)) goto done;
    other = NULL;
    after = read_one(dir, FALSE);
    repeat_first = read_one(dir, TRUE);
    repeat_second = read_one(dir, FALSE);
    if (!same(&first, &repeat_first) || !same(&second, &repeat_second)) goto done;
    printf("alias_close status=%08lx valid_entry=%d continued=%d rewound=%d\n",
        (unsigned long)after.status, after.chars != 0, same(&after, &second), same(&after, &first));
    rc = same(&after, &second) ? 0 : 1;
done:
    if (other) CloseHandle(other);
    CloseHandle(dir);
    return rc;
}

static int child(HANDLE dir, HANDLE ready, HANDLE finish)
{
    struct sample first = read_one(dir, TRUE);
    printf("owner_first status=%08lx valid_entry=%d\n",
           (unsigned long)first.status, first.chars != 0);
    fflush(stdout);
    if (!first.chars || !SetEvent(ready)) return 2;
    /* Exit without explicitly closing dir, to exercise process-table teardown. */
    return WaitForSingleObject(finish, LIMIT_MS) == WAIT_OBJECT_0 ? 0 : 2;
}

static int ownership_control(void)
{
    SECURITY_ATTRIBUTES inherit = {sizeof(inherit), NULL, TRUE};
    STARTUPINFOW start = {0};
    PROCESS_INFORMATION child_info = {0};
    HANDLE dir = open_directory(1), ready = NULL, finish = NULL;
    HANDLE wait_for[2];
    WCHAR exe[MAX_PATH], cmd[MAX_PATH+128];
    DWORD exit_code = 2, len;
    int rc = 2;
    struct sample while_live, after_exit;
    start.cb = sizeof(start);
    if (!dir) goto done;
    if (!(ready = CreateEventW(&inherit, TRUE, FALSE, NULL))) goto done;
    if (!(finish = CreateEventW(&inherit, TRUE, FALSE, NULL))) goto done;
    if (!(len = GetModuleFileNameW(NULL, exe, MAX_PATH)) || len >= MAX_PATH) goto done;
    if (swprintf(cmd, ARRAYSIZE(cmd), L"\"%ls\" child %llu %llu %llu", exe,
        (unsigned long long)(uintptr_t)dir, (unsigned long long)(uintptr_t)ready,
        (unsigned long long)(uintptr_t)finish) < 0) goto done;
    if (!CreateProcessW(exe, cmd, NULL, NULL, TRUE, 0, NULL, NULL, &start, &child_info)) goto done;
    wait_for[0] = ready;
    wait_for[1] = child_info.hProcess;
    if (WaitForMultipleObjects(2, wait_for, FALSE, LIMIT_MS) != WAIT_OBJECT_0) goto done;
    while_live = read_one(dir, FALSE);
    if (!SetEvent(finish)) goto done;
    if (WaitForSingleObject(child_info.hProcess, LIMIT_MS) != WAIT_OBJECT_0 ||
        !GetExitCodeProcess(child_info.hProcess, &exit_code) || exit_code) goto done;
    after_exit = read_one(dir, FALSE);
    printf("peer_live=%08lx valid_entry=%d peer_after_exit=%08lx valid_entry=%d\n",
        (unsigned long)while_live.status, while_live.chars != 0,
        (unsigned long)after_exit.status, after_exit.chars != 0);
    /* Discovery only, not an assertion of a particular NPFS ownership policy. */
    if (while_live.status != PENDING && after_exit.status != PENDING &&
        (while_live.status || while_live.chars) && (after_exit.status || after_exit.chars)) rc = 0;
done:
    if (finish) SetEvent(finish);
    if (child_info.hProcess && WaitForSingleObject(child_info.hProcess, LIMIT_MS) == WAIT_TIMEOUT) {
        TerminateProcess(child_info.hProcess, 2);
        WaitForSingleObject(child_info.hProcess, LIMIT_MS);
    }
    if (child_info.hThread) CloseHandle(child_info.hThread);
    if (child_info.hProcess) CloseHandle(child_info.hProcess);
    if (finish) CloseHandle(finish);
    if (ready) CloseHandle(ready);
    if (dir) CloseHandle(dir);
    return rc;
}

int main(int argc, char **argv)
{
    unsigned int i;
    HANDLE fixtures[3] = {0};
    int aliases, owners = 2;
    HMODULE ntdll = GetModuleHandleW(L"ntdll.dll");
    if (!ntdll) return 2;
    query = (query_directory_fn)(void *)GetProcAddress(ntdll, "NtQueryDirectoryFile");
    open_nt = (create_file_fn)(void *)GetProcAddress(ntdll, "NtCreateFile");
    if (!query || !open_nt) return 2;
    if (argc == 5 && !strcmp(argv[1], "child"))
        return child((HANDLE)(uintptr_t)strtoull(argv[2], NULL, 10),
                     (HANDLE)(uintptr_t)strtoull(argv[3], NULL, 10),
                     (HANDLE)(uintptr_t)strtoull(argv[4], NULL, 10));
    if (argc != 1) return 2;
    for (i=0; i<ARRAYSIZE(fixtures); ++i) {
        WCHAR name[128];
        if (swprintf(name, ARRAYSIZE(name), L"\\\\.\\pipe\\caskport-close-probe-%lu-%llu-%u",
                GetCurrentProcessId(), (unsigned long long)GetTickCount64(), i) < 0) break;
        fixtures[i] = CreateNamedPipeW(name, PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE,
                          PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT, 1, 64, 64, 0, NULL);
        if (fixtures[i] == INVALID_HANDLE_VALUE) break;
    }
    aliases = 2;
    if (i == ARRAYSIZE(fixtures)) {
        aliases = alias_control();
        owners = ownership_control();
    }
    while (i) CloseHandle(fixtures[--i]);
    printf("alias_gate=%d ownership_observation=%d\n", aliases, owners);
    return aliases == 2 || owners == 2 ? 2 : aliases;
}
