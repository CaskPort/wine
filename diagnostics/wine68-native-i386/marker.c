#include <windows.h>
#include <stdio.h>

int main(void)
{
    static const WCHAR key[] = L"Software\\CaskPortNativeRegistryTimer";
    static const WCHAR name[] = L"Marker";
    static const WCHAR value[] = L"native-i386-timer-51953599491";
    WCHAR readback[64];
    DWORD type = 0, size = sizeof(readback);
    HKEY h = NULL;
    LONG create = RegCreateKeyExW(HKEY_CURRENT_USER, key, 0, NULL,
                    REG_OPTION_NON_VOLATILE, KEY_SET_VALUE | KEY_QUERY_VALUE,
                    NULL, &h, NULL);
    if (create != ERROR_SUCCESS) return 1;
    LONG set = RegSetValueExW(h, name, 0, REG_SZ, (const BYTE *)value, sizeof(value));
    LONG read = RegQueryValueExW(h, name, NULL, &type, (BYTE *)readback, &size);
    LONG close = RegCloseKey(h);
    if (set || read || close || type != REG_SZ || size != sizeof(value) ||
        lstrcmpW(value, readback)) return 2;
    puts("MARKER_SET_AND_READBACK_NO_FLUSH");
    return 0;
}
