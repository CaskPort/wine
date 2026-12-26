/* WinMM actual application control. All commands from automated test host. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define MAX_BYTES (4u*1024u*1024u)
static BYTE pcm[MAX_BYTES],pcm2[MAX_BYTES];
#define CHECK(call) do{MMRESULT mm=(call);if(mm!=MMSYSERR_NOERROR){fprintf(stderr,"wave_error line=%d status=%u\n",__LINE__,(unsigned)mm);return 2;}}while(0)
static int command(const char *expected)
{
    char line[32];
    return fgets(line,sizeof line,stdin)&&!strcmp(line,expected);
}
static unsigned load(const char *path,BYTE *buf)
{
    FILE *f=fopen(path,"rb");size_t n;
    if(!f)return 0;
    n=fread(buf,1,MAX_BYTES,f);
    if(!n||n%4||ferror(f)||fgetc(f)!=EOF){fclose(f);return 0;}
    if(fclose(f))return 0;
    return (unsigned)n;
}
static int position(HWAVEOUT out,DWORD *p)
{
    MMTIME mt={.wType=TIME_SAMPLES};
    if(waveOutGetPosition(out,&mt,sizeof mt)!=MMSYSERR_NOERROR||mt.wType!=TIME_SAMPLES)return 0;
    *p=mt.u.sample;return 1;
}
static int wait_pos(HWAVEOUT out,DWORD target,DWORD *p,WAVEHDR *hdr)
{
    ULONGLONG end=GetTickCount64()+6000;
    while(GetTickCount64()<end)
    {
        if(!position(out,p)||(hdr->dwFlags&WHDR_DONE))return 0;
        if(*p>=target)return 1;
        Sleep(5); /* bounded test polling, not a production delay */
    }
    return 0;
}
static int run(const char *mode,unsigned rate,BYTE *buf,unsigned bytes,int second_rate)
{
    HWAVEOUT out=NULL;WAVEHDR hdr={0};HANDLE ev=CreateEventW(NULL,FALSE,FALSE,NULL);
    WAVEFORMATEX fmt={WAVE_FORMAT_PCM,2,rate,rate*4,4,16,0};
    DWORD p=0,q=0;unsigned second_bytes=0;
    if(!ev)return 3;
    CHECK(waveOutOpen(&out,WAVE_MAPPER,&fmt,(DWORD_PTR)ev,0,CALLBACK_EVENT));
    hdr.lpData=(LPSTR)buf;hdr.dwBufferLength=bytes;
    CHECK(waveOutPrepareHeader(out,&hdr,sizeof hdr));
    printf("READY PE%u rate=%u frames=%u phase=%d\n",(unsigned)(sizeof(void*)*8),rate,bytes/4,second_rate);fflush(stdout);
    if(!command("GO\n"))return 4;
    ResetEvent(ev);CHECK(waveOutWrite(out,&hdr,sizeof hdr));
    if(!strcmp(mode,"force"))
    {
        puts("QUEUED");fflush(stdout);
        if(!command("CHECK\n")||!position(out,&p))return 4;
        printf("SUSPENDED_PE samples=%lu done=%u\n",(unsigned long)p,(unsigned)!!(hdr.dwFlags&WHDR_DONE));fflush(stdout);
        if(!command("RESUME\n"))return 4;
    }
    else if(!strcmp(mode,"pause"))
    {
        if(!wait_pos(out,rate/4,&p,&hdr))return 4;
        CHECK(waveOutPause(out));if(!position(out,&p))return 4;
        printf("PAUSED samples=%lu\n",(unsigned long)p);fflush(stdout);
        if(!command("RESUME\n")||!position(out,&q))return 4;
        printf("PAUSE_OBSERVED samples=%lu\n",(unsigned long)q);fflush(stdout);
        CHECK(waveOutRestart(out));
    }
    else if(!strcmp(mode,"reset"))
    {
        if(!wait_pos(out,rate/4,&p,&hdr))return 4;
        CHECK(waveOutReset(out));
        if(!(hdr.dwFlags&WHDR_DONE)||(hdr.dwFlags&WHDR_INQUEUE)||!position(out,&q))return 4;
        printf("RESET_DONE before=%lu after=%lu\n",(unsigned long)p,(unsigned long)q);fflush(stdout);
        CHECK(waveOutUnprepareHeader(out,&hdr,sizeof hdr));
        second_bytes=load("second.pcm",pcm2);if(!second_bytes)return 4;
        memset(&hdr,0,sizeof hdr);hdr.lpData=(LPSTR)pcm2;hdr.dwBufferLength=second_bytes;
        CHECK(waveOutPrepareHeader(out,&hdr,sizeof hdr));ResetEvent(ev);
        CHECK(waveOutWrite(out,&hdr,sizeof hdr));
    }
    if(WaitForSingleObject(ev,20000)!=WAIT_OBJECT_0||!(hdr.dwFlags&WHDR_DONE))return 4;
    if(!position(out,&p))return 4;
    CHECK(waveOutUnprepareHeader(out,&hdr,sizeof hdr));CHECK(waveOutClose(out));CloseHandle(ev);
    printf("DONE PE%u rate=%u frames=%u position=%lu phase=%d\n",
           (unsigned)(sizeof(void*)*8),rate,(second_bytes?second_bytes:bytes)/4,(unsigned long)p,second_rate);
    fflush(stdout);return 0;
}
int main(int argc,char **argv)
{
    unsigned bytes;int rc;
    if(argc!=2||(strcmp(argv[1],"force")&&strcmp(argv[1],"pause")&&strcmp(argv[1],"reset")&&strcmp(argv[1],"rate")))return 2;
    bytes=load("stimulus.pcm",pcm);if(!bytes)return 2;
    if(strcmp(argv[1],"rate"))return run(argv[1],48000,pcm,bytes,0);
    rc=run("reference",44100,pcm,bytes,0);if(rc)return rc;
    bytes=load("second.pcm",pcm2);if(!bytes)return 2;
    return run("reference",48000,pcm2,bytes,1);
}
