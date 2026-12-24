#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "fixture.h"
int main(void)
{
    static const unsigned char expected_out[][3]={{2,0xa4,0x51},{2,0xa4,0x52},{2,0xa4,0x53},{2,0xb4,0x61},{2,0xb4,0x71}};
    static const unsigned char expected_in[][3]={{1,0x35,0xa1},{1,0x35,0xa2},{1,0x35,0xa3},{1,0x45,0xb1},{1,0x45,0xc1}};
    unsigned n=0;
    unsigned char out[3],in[3];
    assert(sizeof(descriptor)==38);
    for (unsigned role=0;role<3;role++)
        for (unsigned step=0;step<(role==0?3u:1u);step++)
        {
            reports(role,step,out,in);
            assert(!memcmp(out,expected_out[n],3)&&!memcmp(in,expected_in[n],3));
            n++;
        }
    assert(n==5);
    puts("UHID_TWIN_DISJOINT_PAYLOAD_PASS");
}
