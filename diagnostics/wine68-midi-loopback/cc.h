#ifndef CASKPORT_CC_H
#define CASKPORT_CC_H
#include <stdint.h>
/* General-purpose non-note control messages only. */
static const unsigned request[3] = {2, 16, 33};
static const unsigned reply[3] = {5, 17, 77};
static inline uint32_t pack_cc(unsigned channel, unsigned control, unsigned value)
{
    return (0xb0u | channel) | (control << 8) | (value << 16);
}
#endif
