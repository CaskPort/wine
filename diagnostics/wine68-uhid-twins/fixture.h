#ifndef CASK_UHID_FIXTURE_H
#define CASK_UHID_FIXTURE_H
#define FIXTURE_VID 0xf123
#define FIXTURE_PID 0xc401
#define FIXTURE_PAGE 0xff00
#define FIXTURE_USAGE 1
#define FIXTURE_LENGTH 3
#ifndef _WIN32
static const unsigned char descriptor[] = {
    0x06,0x00,0xff, 0x09,0x01, 0xa1,0x01, /* vendor-defined application */
    0x85,0x01, 0x09,0x02, 0x15,0x00, 0x26,0xff,0x00,
    0x75,0x08, 0x95,0x02, 0x81,0x02, /* report ID 1: two input bytes */
    0x85,0x02, 0x09,0x03, 0x15,0x00, 0x26,0xff,0x00,
    0x75,0x08, 0x95,0x02, 0x91,0x02, /* report ID 2: two output bytes */
    0xc0
};
#endif
/* A retains its identity for 3 transactions. B is removed and reattached
 * with the same serial, but a different generation payload. */
static inline void reports(unsigned role,unsigned step,unsigned char out[3],unsigned char in[3])
{
    out[0]=2; in[0]=1;
    out[1]=(unsigned char)(role==0 ? 0xa4 : 0xb4);
    in[1]=(unsigned char)(role==0 ? 0x35 : 0x45);
    out[2]=(unsigned char)(role==0 ? 0x51+step : role==1 ? 0x61 : 0x71);
    in[2]=(unsigned char)(role==0 ? 0xa1+step : role==1 ? 0xb1 : 0xc1);
}
#endif
