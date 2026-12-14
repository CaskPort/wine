#!/bin/bash
set -euo pipefail
for bits in 64 32; do
    triplet=x86_64-w64-mingw32
    fmt=pei-x86-64
    if [[ $bits == 32 ]]; then triplet=i686-w64-mingw32; fmt=pei-i386; fi
    for api in ds mf; do
        "$triplet-gcc" -std=c11 -Wall -Wextra -Werror -O2 "$api.c" -o "$api$bits.exe" \
            -lstrmiids -lole32 -lmfplat -lmfreadwrite -lmfuuid -luuid
        "$triplet-objdump" -f "$api$bits.exe" | grep -F "file format $fmt"
    done
done
