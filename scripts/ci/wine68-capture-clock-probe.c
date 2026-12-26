/* Baseline diagnostic only: shared capture from the isolated PA monitor. */
#define COBJMACROS
#define INITGUID
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <mmreg.h>
#include <stdio.h>
#include <string.h>
#define CHECK(x) do {HRESULT hr=(x);if(FAILED(hr)){fprintf(stderr,"capture line=%d hr=%08lx\n",__LINE__,(unsigned long)hr);return 2;}}while(0)
static int command(const char *expected){char b[32];return fgets(b,sizeof b,stdin)&&!strcmp(b,expected);}
static UINT32 wait_packet(IAudioCaptureClient *capture,HANDLE ev)
{
    UINT32 frames=0;ULONGLONG deadline=GetTickCount64()+5000;
    do {
        if(FAILED(IAudioCaptureClient_GetNextPacketSize(capture,&frames)))return 0;
        if(frames)return frames;
        if(WaitForSingleObject(ev,100)==WAIT_FAILED)return 0;
    }while(GetTickCount64()<deadline);
    return 0;
}
static UINT32 nonzero(const BYTE *p,UINT32 frames)
{
    UINT32 r=0;for(UINT32 i=0;i<frames;i++)if(p[4*i]||p[4*i+1]||p[4*i+2]||p[4*i+3])r++;
    return r;
}
int main(void)
{
    IMMDeviceEnumerator *enumerator=NULL;IMMDevice *device=NULL;IAudioClient *client=NULL;
    IAudioCaptureClient *capture=NULL;IAudioClock *clock=NULL;IAudioClock2 *clock2=NULL;HANDLE ev=NULL;
    WAVEFORMATEX fmt={WAVE_FORMAT_PCM,2,48000,192000,4,16,0};UINT64 freq=0,before=99,before_dev=99,p0,p1,p2,q0,q1,d0,d1,packet0,packet1,pq0,pq1;
    UINT32 buf,frames,again,pad,flags,flags1,active=0,total=0;BYTE *data;
    FILE *out=fopen("captured.pcm","wb");if(!out)return 3;
    CHECK(CoInitializeEx(NULL,COINIT_MULTITHREADED));
    CHECK(CoCreateInstance(&CLSID_MMDeviceEnumerator,NULL,CLSCTX_INPROC_SERVER,&IID_IMMDeviceEnumerator,(void**)&enumerator));
    CHECK(IMMDeviceEnumerator_GetDefaultAudioEndpoint(enumerator,eCapture,eMultimedia,&device));
    CHECK(IMMDevice_Activate(device,&IID_IAudioClient,CLSCTX_INPROC_SERVER,NULL,(void**)&client));
    CHECK(IAudioClient_Initialize(client,AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_EVENTCALLBACK|AUDCLNT_STREAMFLAGS_NOPERSIST,10000000,0,&fmt,NULL));
    CHECK(IAudioClient_GetService(client,&IID_IAudioCaptureClient,(void**)&capture));
    CHECK(IAudioClient_GetService(client,&IID_IAudioClock,(void**)&clock));
    CHECK(IAudioClock_QueryInterface(clock,&IID_IAudioClock2,(void**)&clock2));
    CHECK(IAudioClock_GetFrequency(clock,&freq));CHECK(IAudioClient_GetBufferSize(client,&buf));
    CHECK(IAudioClock_GetPosition(clock,&before,NULL));CHECK(IAudioClock2_GetDevicePosition(clock2,&before_dev,NULL));
    if(freq!=192000||!buf||buf>48000||before||before_dev||!(ev=CreateEventW(NULL,FALSE,FALSE,NULL)))return 3;
    CHECK(IAudioClient_SetEventHandle(client,ev));
    printf("READY PE%u freq=192000 buffer=%u initial=0 initial_device=0\n",(unsigned)(8*sizeof(void*)),buf);fflush(stdout);
    if(!command("GO\n"))return 4;
    CHECK(IAudioClient_Start(client));if(!wait_packet(capture,ev))return 4;
    CHECK(IAudioClient_GetCurrentPadding(client,&pad));CHECK(IAudioCaptureClient_GetBuffer(capture,&data,&frames,&flags,&packet0,&pq0));
    if(!frames||frames>pad||!pq0)return 4;
    CHECK(IAudioClock_GetPosition(clock,&p0,&q0));CHECK(IAudioClock2_GetDevicePosition(clock2,&d0,NULL));
    CHECK(IAudioCaptureClient_ReleaseBuffer(capture,0));
    CHECK(IAudioCaptureClient_GetBuffer(capture,&data,&again,&flags1,&packet1,&pq1));
    if(frames!=again||flags!=flags1||packet0!=packet1||pq0!=pq1)return 4;
    CHECK(IAudioClock_GetPosition(clock,&p1,&q1));CHECK(IAudioClock2_GetDevicePosition(clock2,&d1,NULL));
    printf("UNRELEASED pad=%u frames=%u first=%llu second=%llu device0=%llu device1=%llu packet=%llu packet_qpc=%llu qpc0=%llu qpc1=%llu\n",pad,frames,(unsigned long long)p0,(unsigned long long)p1,(unsigned long long)d0,(unsigned long long)d1,(unsigned long long)packet0,(unsigned long long)pq0,(unsigned long long)q0,(unsigned long long)q1);fflush(stdout);
    CHECK(IAudioCaptureClient_ReleaseBuffer(capture,frames));
    puts("READING");fflush(stdout);
    ULONGLONG deadline=GetTickCount64()+16000;
    while(active<144000)
    {
        if(GetTickCount64()>=deadline||!wait_packet(capture,ev))return 5;
        CHECK(IAudioCaptureClient_GetBuffer(capture,&data,&frames,&flags,&packet0,&pq0));
        if(!frames||frames>buf||!pq0)return 5;
        if(flags&AUDCLNT_BUFFERFLAGS_SILENT){static BYTE zero[192000];if(fwrite(zero,4,frames,out)!=frames)return 5;}
        else {if(fwrite(data,4,frames,out)!=frames)return 5;active+=nonzero(data,frames);}
        total+=frames;CHECK(IAudioCaptureClient_ReleaseBuffer(capture,frames));
        if(total>16*48000)return 5;
    }
    if(fclose(out))return 5;
    printf("CAPTURED active=%u total=%u\n",active,total);fflush(stdout);
    if(!wait_packet(capture,ev))return 5;
    CHECK(IAudioClient_Stop(client));CHECK(IAudioClient_GetCurrentPadding(client,&pad));
    CHECK(IAudioClock_GetPosition(clock,&p0,&q0));Sleep(100);CHECK(IAudioClock_GetPosition(clock,&p1,&q1));
    CHECK(IAudioClock2_GetDevicePosition(clock2,&d0,NULL));
    CHECK(IAudioClient_Reset(client));CHECK(IAudioClock_GetPosition(clock,&p2,NULL));
    printf("STOP_RESET stopped0=%llu stopped1=%llu device=%llu pad=%u qpc0=%llu qpc1=%llu reset=%llu\n",(unsigned long long)p0,(unsigned long long)p1,(unsigned long long)d0,pad,(unsigned long long)q0,(unsigned long long)q1,(unsigned long long)p2);fflush(stdout);
    CHECK(IAudioClient_Start(client));if(!wait_packet(capture,ev))return 6;
    CHECK(IAudioClock_GetPosition(clock,&p0,NULL));CHECK(IAudioClock2_GetDevicePosition(clock2,&d0,NULL));
    CHECK(IAudioClient_Stop(client));
    printf("RESTART stream=%llu device=%llu\n",(unsigned long long)p0,(unsigned long long)d0);fflush(stdout);
    IAudioClock2_Release(clock2);IAudioClock_Release(clock);IAudioCaptureClient_Release(capture);IAudioClient_Release(client);
    IMMDevice_Release(device);IMMDeviceEnumerator_Release(enumerator);CloseHandle(ev);CoUninitialize();return 0;
}
