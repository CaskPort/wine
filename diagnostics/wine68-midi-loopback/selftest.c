#include <assert.h>
#include <stdio.h>
#include "cc.h"

int main(void)
{
    assert(pack_cc(request[0],request[1],request[2]) == UINT32_C(0x2110b2));
    assert(pack_cc(reply[0],reply[1],reply[2]) == UINT32_C(0x4d11b5));
    assert(pack_cc(reply[0],reply[1],reply[2]+1) == UINT32_C(0x4e11b5));
    for (unsigned c=0; c<16; ++c)
        for (unsigned k=0; k<128; ++k)
            for (unsigned v=0; v<128; ++v)
            {
                uint32_t n=pack_cc(c,k,v);
                assert((n & 255) == (0xb0 | c));
                assert(((n >> 8) & 255) == k);
                assert(((n >> 16) & 255) == v);
                assert((n >> 24) == 0);
            }
    puts("CC_ENCODING_PASS 262144 distinct controller combinations");
    return 0;
}
