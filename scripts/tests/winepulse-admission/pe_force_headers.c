/* Matched forced suspend/Pause/prewarm header variants, diagnostic only. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <string.h>
#define FRAMES 144000u
#define PAD 9600u
static BYTE auditory[FRAMES*4],silence[PAD*4],combined[(FRAMES+PAD)*4];
struct callbacks {
    WAVEHDR first,second;
    HANDLE event;
    LONG target;
    volatile LONG count,first_order,second_order,invalid;
};
#define CHECK(call) do{MMRESULT mm=(call);if(mm!=MMSYSERR_NOERROR){fprintf(stderr,"wave_error line=%d status=%u\n",__LINE__,(unsigned)mm);return 2;}}while(0)
static LONG read_long(volatile LONG *p){return InterlockedCompareExchange(p,0,0);}
static void CALLBACK done_callback(HWAVEOUT wave,UINT message,DWORD_PTR instance,DWORD_PTR p1,DWORD_PTR p2)
{
    struct callbacks *s=(struct callbacks *)instance;
    WAVEHDR *h=(WAVEHDR *)p1;LONG order;
    (void)wave;(void)p2;
    if(message!=WOM_DONE)return;
    order=InterlockedIncrement(&s->count);
    if(!(h==&s->first || (s->target==2&&h==&s->second)))
        InterlockedExchange(&s->invalid,1);
    else if(!(h->dwFlags&WHDR_DONE)||(h->dwFlags&WHDR_INQUEUE))
        InterlockedExchange(&s->invalid,1);
    else if(h==&s->first)
    {
        if(order!=1||InterlockedCompareExchange(&s->first_order,order,0)!=0)
            InterlockedExchange(&s->invalid,1);
    }
    else
    {
        if(order!=2||InterlockedCompareExchange(&s->second_order,order,0)!=0)
            InterlockedExchange(&s->invalid,1);
    }
    if(order>s->target)InterlockedExchange(&s->invalid,1);
    SetEvent(s->event);
}
static int load(const char *path,BYTE *buffer,size_t bytes)
{
    FILE *f=fopen(path,"rb");int ok;
    if(!f)return 0;
    ok=fread(buffer,1,bytes,f)==bytes&&fgetc(f)==EOF&&!ferror(f);
    return fclose(f)==0&&ok;
}
static int command(const char *expected)
{
    char line[16];
    return fgets(line,sizeof line,stdin)&&!strcmp(line,expected);
}
static int position(HWAVEOUT out,DWORD *p)
{
    MMTIME mt={.wType=TIME_SAMPLES};
    if(waveOutGetPosition(out,&mt,sizeof mt)!=MMSYSERR_NOERROR||mt.wType!=TIME_SAMPLES)return 0;
    *p=mt.u.sample;return 1;
}
static unsigned pending(const struct callbacks *s)
{
    return (unsigned)(!(s->first.dwFlags&WHDR_DONE)&&(s->first.dwFlags&WHDR_INQUEUE))+
           (unsigned)(s->target==2&&!(s->second.dwFlags&WHDR_DONE)&&(s->second.dwFlags&WHDR_INQUEUE));
}
int main(int argc,char **argv)
{
    struct callbacks s;HWAVEOUT out=NULL;unsigned total,first,second=0;
    unsigned i;int mode;ULONGLONG end;DWORD p=0;
    WAVEFORMATEX fmt={WAVE_FORMAT_PCM,2,48000,192000,4,16,0};
    memset(&s,0,sizeof s);
    if(argc!=2)return 3;
    mode=!strcmp(argv[1],"single")?0:!strcmp(argv[1],"single-tail")?1:!strcmp(argv[1],"two-tail")?2:-1;
    if(mode<0||!load("audible.pcm",auditory,sizeof auditory))return 3;
    if(mode)
    {
        if(!load("guard.pcm",silence,sizeof silence))return 3;
        for(i=0;i<sizeof silence;i++)if(silence[i])return 3;
    }
    s.target=mode==2?2:1;total=FRAMES+(mode?PAD:0);
    first=mode==1?FRAMES+PAD:FRAMES;second=mode==2?PAD:0;
    if(mode==1)
    {
        memcpy(combined,auditory,sizeof auditory);
        memcpy(combined+sizeof auditory,silence,sizeof silence);
    }
    s.first.lpData=(LPSTR)(mode==1?combined:auditory);
    s.first.dwBufferLength=first*4;
    s.second.lpData=(LPSTR)silence;s.second.dwBufferLength=second*4;
    if(!(s.event=CreateEventW(NULL,FALSE,FALSE,NULL)))return 3;
    CHECK(waveOutOpen(&out,WAVE_MAPPER,&fmt,(DWORD_PTR)done_callback,(DWORD_PTR)&s,CALLBACK_FUNCTION));
    CHECK(waveOutPrepareHeader(out,&s.first,sizeof s.first));
    if(s.target==2)CHECK(waveOutPrepareHeader(out,&s.second,sizeof s.second));
    printf("READY PE%u mode=%s headers=%ld first=%u second=%u total=%u\n",(unsigned)(sizeof(void*)*8),argv[1],
           (long)s.target,first,second,total);fflush(stdout);
    if(!command("GO\n"))return 4;
    CHECK(waveOutWrite(out,&s.first,sizeof s.first));
    if(s.target==2)
    {
        if(read_long(&s.count)!=0||(s.first.dwFlags&WHDR_DONE))return 4;
        CHECK(waveOutWrite(out,&s.second,sizeof s.second));
    }
    if(read_long(&s.count)!=0||(s.first.dwFlags&WHDR_DONE))return 4;
    printf("QUEUED headers=%ld first_pending=1 second_pending=%u\n",(long)s.target,
           (unsigned)(s.target==2&&!(s.second.dwFlags&WHDR_DONE)&&(s.second.dwFlags&WHDR_INQUEUE)));fflush(stdout);
    if(s.target==2&&(!(s.second.dwFlags&WHDR_INQUEUE)||(s.second.dwFlags&WHDR_DONE)))return 4;
    if(!command("CHECK\n")||!position(out,&p))return 4;
    printf("SUSPENDED_PE samples=%lu pending=%u callbacks=%ld\n",(unsigned long)p,pending(&s),(long)read_long(&s.count));fflush(stdout);
    if(pending(&s)!=(unsigned)s.target||read_long(&s.count)!=0||read_long(&s.invalid))return 4;
    CHECK(waveOutPause(out));
    if(!position(out,&p))return 4;
    printf("PAUSED_PE samples=%lu pending=%u callbacks=%ld\n",(unsigned long)p,pending(&s),(long)read_long(&s.count));fflush(stdout);
    if(!command("RESUME\n")||!position(out,&p))return 4;
    printf("PAUSE_OBSERVED samples=%lu pending=%u callbacks=%ld\n",(unsigned long)p,pending(&s),(long)read_long(&s.count));fflush(stdout);
    CHECK(waveOutRestart(out));puts("RESTARTED_PE");fflush(stdout);
    end=GetTickCount64()+20000;
    while(read_long(&s.first_order)!=1||(s.target==2&&read_long(&s.second_order)!=2))
    {
        if(read_long(&s.invalid)||GetTickCount64()>=end||WaitForSingleObject(s.event,1000)==WAIT_FAILED)return 4;
    }
    if(read_long(&s.invalid)||read_long(&s.count)!=s.target||
       !(s.first.dwFlags&WHDR_DONE)||(s.first.dwFlags&WHDR_INQUEUE)||
       (s.target==2&&(!(s.second.dwFlags&WHDR_DONE)||(s.second.dwFlags&WHDR_INQUEUE))))return 4;
    if(!position(out,&p))return 4;
    CHECK(waveOutUnprepareHeader(out,&s.first,sizeof s.first));
    if(s.target==2)CHECK(waveOutUnprepareHeader(out,&s.second,sizeof s.second));
    CHECK(waveOutClose(out));
    if(read_long(&s.invalid)||read_long(&s.count)!=s.target)return 4;
    CloseHandle(s.event);
    printf("DONE PE%u mode=%s callbacks=%ld first_order=%ld second_order=%ld total=%u position=%lu\n",
           (unsigned)(sizeof(void*)*8),argv[1],(long)read_long(&s.count),(long)read_long(&s.first_order),
           (long)read_long(&s.second_order),total,(unsigned long)p);
    fflush(stdout);return 0;
}
