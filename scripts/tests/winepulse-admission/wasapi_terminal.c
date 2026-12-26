/* Diagnostic-only: reproduce the public WASAPI operations used by WinMM,
 * with a separately controlled terminal Stop/Reset. No product changes. */
#define COBJMACROS
#define INITGUID
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <mmreg.h>
#include <stdio.h>
#include <string.h>
#define FRAMES 144000u
#define AC_BUFLEN (10 * 100000)
static BYTE pcm[FRAMES*4];
#define CHECK(call) do{HRESULT hr=(call);if(FAILED(hr)){fprintf(stderr,"wasapi_error line=%d hr=%08lx\n",__LINE__,(unsigned long)hr);return 2;}}while(0)
static int command(const char *expected){char b[32];return fgets(b,sizeof b,stdin)&&!strcmp(b,expected);}
struct check_gate {HANDLE ready;BOOL ok;};
static DWORD WINAPI check_command(void *arg)
{
    struct check_gate *g=arg;
    g->ok=command("CHECK\n");
    SetEvent(g->ready);return 0;
}
static HRESULT fill(IAudioClient *client,IAudioRenderClient *render,UINT32 total,UINT32 *submitted)
{
    UINT32 pad,frames;BYTE *data;HRESULT hr;
    if(FAILED(hr=IAudioClient_GetCurrentPadding(client,&pad)))return hr;
    if(pad>total)return E_FAIL;
    frames=total-pad;
    if(frames>FRAMES-*submitted)frames=FRAMES-*submitted;
    if(!frames)return S_OK;
    if(FAILED(hr=IAudioRenderClient_GetBuffer(render,frames,&data)))return hr;
    memcpy(data,pcm+*submitted*4,(size_t)frames*4);
    if(FAILED(hr=IAudioRenderClient_ReleaseBuffer(render,frames,0)))return hr;
    *submitted+=frames;return S_OK;
}
int main(int argc,char **argv)
{
    IMMDeviceEnumerator *enumerator=NULL;IMMDevice *device=NULL;
    IAudioClient *client=NULL;IAudioRenderClient *render=NULL;IAudioClock *clock=NULL;
    HANDLE event=NULL,reader=NULL,waits[2];struct check_gate gate={0};UINT32 buffer=0,pad=0,submitted=0;
    UINT64 position=0,frequency=0;ULONGLONG deadline;
    FILE *f=fopen("stimulus.pcm","rb");
    WAVEFORMATEX fmt={WAVE_FORMAT_PCM,2,48000,192000,4,16,0};
    int hold;
    if(argc!=2||(strcmp(argv[1],"immediate")&&strcmp(argv[1],"monitor-hold")))return 3;
    hold=!strcmp(argv[1],"monitor-hold");
    if(!f||fread(pcm,4,FRAMES,f)!=FRAMES||fgetc(f)!=EOF||ferror(f)||fclose(f))return 3;
    CHECK(CoInitializeEx(NULL,COINIT_MULTITHREADED));
    CHECK(CoCreateInstance(&CLSID_MMDeviceEnumerator,NULL,CLSCTX_INPROC_SERVER,&IID_IMMDeviceEnumerator,(void**)&enumerator));
    CHECK(IMMDeviceEnumerator_GetDefaultAudioEndpoint(enumerator,eRender,eMultimedia,&device));
    CHECK(IMMDevice_Activate(device,&IID_IAudioClient,CLSCTX_INPROC_SERVER,NULL,(void**)&client));
    CHECK(IAudioClient_Initialize(client,AUDCLNT_SHAREMODE_SHARED,
        AUDCLNT_STREAMFLAGS_EVENTCALLBACK|AUDCLNT_STREAMFLAGS_NOPERSIST|AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
        AC_BUFLEN,0,&fmt,NULL));
    CHECK(IAudioClient_GetService(client,&IID_IAudioRenderClient,(void**)&render));
    CHECK(IAudioClient_GetService(client,&IID_IAudioClock,(void**)&clock));
    CHECK(IAudioClient_GetBufferSize(client,&buffer));
    CHECK(IAudioClock_GetFrequency(clock,&frequency));
    if(!buffer||buffer>FRAMES||frequency!=192000||!(event=CreateEventW(NULL,FALSE,FALSE,NULL)))return 3;
    CHECK(IAudioClient_SetEventHandle(client,event));
    printf("READY PE%u rate=48000 frames=144000 buffer=%u frequency=%llu\n",(unsigned)(sizeof(void*)*8),buffer,(unsigned long long)frequency);fflush(stdout);
    if(!command("GO\n"))return 4;
    CHECK(fill(client,render,buffer,&submitted));CHECK(IAudioClient_Start(client));
    puts("QUEUED");fflush(stdout);
    /* Match WinMM event-driven filling during the 3.5s host suspension.
     * Dedicated command thread never accesses the audio client. */
    if(!(gate.ready=CreateEventW(NULL,TRUE,FALSE,NULL))||
       !(reader=CreateThread(NULL,0,check_command,&gate,0,NULL)))return 4;
    waits[0]=gate.ready;waits[1]=event;
    deadline=GetTickCount64()+10000;
    for(;;)
    {
        DWORD w=WaitForMultipleObjects(2,waits,FALSE,100);
        if(w==WAIT_OBJECT_0)break;
        if(GetTickCount64()>=deadline||w==WAIT_FAILED)return 4;
        if(w==WAIT_OBJECT_0+1)CHECK(fill(client,render,buffer,&submitted));
    }
    if(WaitForSingleObject(reader,1000)!=WAIT_OBJECT_0||!gate.ok)return 4;
    CloseHandle(reader);CloseHandle(gate.ready);
    CHECK(IAudioClock_GetPosition(clock,&position,NULL));CHECK(IAudioClient_GetCurrentPadding(client,&pad));
    printf("SUSPENDED_PE bytes=%llu padding=%u submitted=%u\n",(unsigned long long)position,pad,submitted);fflush(stdout);
    CHECK(IAudioClient_Stop(client));CHECK(IAudioClock_GetPosition(clock,&position,NULL));
    printf("PAUSED_PE bytes=%llu\n",(unsigned long long)position);fflush(stdout);
    if(!command("RESUME\n"))return 4;
    CHECK(IAudioClock_GetPosition(clock,&position,NULL));
    printf("PAUSE_OBSERVED bytes=%llu\n",(unsigned long long)position);fflush(stdout);
    CHECK(fill(client,render,buffer,&submitted));CHECK(IAudioClient_Start(client));
    puts("RESTARTED_PE");fflush(stdout);
    deadline=GetTickCount64()+20000;
    for(;;)
    {
        CHECK(IAudioClock_GetPosition(clock,&position,NULL));CHECK(IAudioClient_GetCurrentPadding(client,&pad));
        if(submitted==FRAMES&&position==(UINT64)FRAMES*4&&pad==0)break;
        DWORD w;
        if(position>(UINT64)submitted*4||GetTickCount64()>=deadline||(w=WaitForSingleObject(event,100))==WAIT_FAILED)return 4;
        if(w==WAIT_OBJECT_0)CHECK(fill(client,render,buffer,&submitted));
    }
    /* Immediate arm must not wait for stdout processing or host commands
     * before stopping: writes to stdout follow Stop and Reset. */
    if(hold)
    {
        printf("CLOCK_COMPLETE bytes=%llu padding=%u submitted=%u\n",(unsigned long long)position,pad,submitted);fflush(stdout);
        if(!command("RESUME\n"))return 4;
    }
    CHECK(IAudioClient_Stop(client));CHECK(IAudioClient_Reset(client));
    if(!hold)printf("CLOCK_COMPLETE bytes=%llu padding=%u submitted=%u\n",(unsigned long long)position,pad,submitted);
    CHECK(IAudioClock_GetPosition(clock,&position,NULL));CHECK(IAudioClient_GetCurrentPadding(client,&pad));
    if(position||pad)return 4;
    IAudioRenderClient_Release(render);IAudioClock_Release(clock);IAudioClient_Release(client);
    IMMDevice_Release(device);IMMDeviceEnumerator_Release(enumerator);CloseHandle(event);CoUninitialize();
    puts("STOP_RESET_RELEASED bytes=0 padding=0");fflush(stdout);return 0;
}
