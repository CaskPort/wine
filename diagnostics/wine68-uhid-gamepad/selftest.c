#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "fixture.h"
int main(void)
{
    assert(sizeof(descriptor)==45);
    for(unsigned step=0;step<3;step++)
    {
        assert(reports[step][0]==1);
        assert((int8_t)reports[step][1]==axes[step][0]);
        assert((int8_t)reports[step][2]==axes[step][1]);
        assert(reports[step][3]==buttons[step]);
    }
    assert(buttons[0]==9&&buttons[1]==2&&buttons[2]==0);
    puts("UHID_GAMEPAD_TRANSITION_SELFTEST_PASS");
}
