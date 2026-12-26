#include <windows.h>
#include <stdio.h>
int main(void)
{
    HKEY def = NULL;
    LONG open = RegOpenKeyExW(HKEY_USERS,L".Default",0,KEY_READ,&def);
    LONG machine = RegFlushKey(HKEY_LOCAL_MACHINE), user = RegFlushKey(HKEY_CURRENT_USER);
    LONG defaults = open == ERROR_SUCCESS ? RegFlushKey(def) : open;
    if (def) RegCloseKey(def);
    printf("PREFIX_FLUSH HKLM=%ld HKCU=%ld HKU_DEFAULT=%ld OPEN=%ld\n",
           machine,user,defaults,open);
    return machine || user || defaults || open ? 1 : 0;
}
