/* Diagnostic-only WinMM Pause/Restart arm. Not pure PA backpressure. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <string.h>
#define FRAMES 144000u
static BYTE pcm[FRAMES*4];
#define CHECK(call) do{MMRESULT mm=(call);if(mm!=MMSYSERR_NOERROR){fprintf(stderr,"wave_error line=%d status=%u\n",__LINE__,(unsigned)mm);return 2;}}while(0)
static int command(const char *expected){char line[32];return fgets(line,sizeof line,stdin)&&!strcmp(line,expected);}
static int position(HWAVEOUT out,DWORD *p)
{
    MMTIME mt={.wType=TIME_SAMPLES};
    if(waveOutGetPosition(out,&mt,sizeof mt)!=MMSYSERR_NOERROR||mt.wType!=TIME_SAMPLES)return 0;
    *p=mt.u.sample;return 1;
}
int main(void)
{
    FILE *f=fopen("stimulus.pcm","rb");HWAVEOUT out=NULL;WAVEHDR hdr={0};
    HANDLE ev=CreateEventW(NULL,FALSE,FALSE,NULL);DWORD p=0,q=0;
    WAVEFORMATEX fmt={WAVE_FORMAT_PCM,2,48000,192000,4,16,0};
    if(!ev||!f||fread(pcm,4,FRAMES,f)!=FRAMES||fgetc(f)!=EOF||ferror(f)||fclose(f))return 3;
    CHECK(waveOutOpen(&out,WAVE_MAPPER,&fmt,(DWORD_PTR)ev,0,CALLBACK_EVENT));
    hdr.lpData=(LPSTR)pcm;hdr.dwBufferLength=sizeof pcm;CHECK(waveOutPrepareHeader(out,&hdr,sizeof hdr));
    printf("READY PE%u rate=48000 frames=144000 phase=0\n",(unsigned)(sizeof(void*)*8));fflush(stdout);
    if(!command("GO\n"))return 4;
    ResetEvent(ev);CHECK(waveOutWrite(out,&hdr,sizeof hdr));puts("QUEUED");fflush(stdout);
    if(!command("CHECK\n")||!position(out,&p))return 4;
    printf("SUSPENDED_PE samples=%lu done=%u\n",(unsigned long)p,(unsigned)!!(hdr.dwFlags&WHDR_DONE));fflush(stdout);
    if(hdr.dwFlags&WHDR_DONE)
    {
        puts("PAUSE_SKIPPED done=1");fflush(stdout);
        if(!command("RESUME\n"))return 4;
    }
    else
    {
        CHECK(waveOutPause(out));if(!position(out,&p))return 4;
        printf("PAUSED_PE samples=%lu done=%u\n",(unsigned long)p,(unsigned)!!(hdr.dwFlags&WHDR_DONE));fflush(stdout);
        if(!command("RESUME\n")||!position(out,&q))return 4;
        printf("PAUSE_OBSERVED samples=%lu done=%u\n",(unsigned long)q,(unsigned)!!(hdr.dwFlags&WHDR_DONE));fflush(stdout);
        CHECK(waveOutRestart(out));puts("RESTARTED_PE");fflush(stdout);
    }
    if(WaitForSingleObject(ev,20000)!=WAIT_OBJECT_0||!(hdr.dwFlags&WHDR_DONE))return 4;
    if(!position(out,&p))return 4;
    CHECK(waveOutUnprepareHeader(out,&hdr,sizeof hdr));CHECK(waveOutClose(out));CloseHandle(ev);
    printf("DONE PE%u rate=48000 frames=144000 position=%lu phase=0\n",(unsigned)(sizeof(void*)*8),(unsigned long)p);fflush(stdout);
    return 0;
}
