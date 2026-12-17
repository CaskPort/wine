#define COBJMACROS
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <mferror.h>
#include <stdio.h>

#define TRY(x) do { HRESULT hr_=(x); if(FAILED(hr_)){ \
    printf("ERROR %d %08lx\n",__LINE__,(unsigned long)hr_);return 1;} } while(0)

static void negotiate(HRESULT hr) {
    if(SUCCEEDED(hr)) return;
    int unsupported=hr==MF_E_UNSUPPORTED_BYTESTREAM_TYPE || hr==MF_E_INVALIDMEDIATYPE ||
        hr==MF_E_TOPO_CODEC_NOT_FOUND || hr==MF_E_INVALIDSTREAMNUMBER;
    printf("%s negotiation %08lx\n",unsupported?"UNSUPPORTED":"ERROR",(unsigned long)hr);
    exit(unsupported?77:1);
}

int main(int argc,char **argv) {
    if(argc!=3) return 2;
    int audio=argv[1][0]=='a';
    DWORD stream=audio?MF_SOURCE_READER_FIRST_AUDIO_STREAM:MF_SOURCE_READER_FIRST_VIDEO_STREAM;
    IMFSourceReader *r=NULL;
    IMFAttributes *attrs=NULL;
    IMFMediaType *t=NULL,*got=NULL;
    WCHAR path[MAX_PATH],file[MAX_PATH];
    GUID subtype;
    UINT32 stride=640;
    setvbuf(stdout,NULL,_IONBF,0);
    if(!MultiByteToWideChar(CP_UTF8,0,argv[2],-1,file,MAX_PATH)) return 1;
    DWORD len=GetFullPathNameW(file,MAX_PATH,path,NULL);
    if(!len||len>=MAX_PATH) return 1;
    TRY(CoInitializeEx(NULL,COINIT_MULTITHREADED));
    TRY(MFStartup(MF_VERSION,MFSTARTUP_FULL));
    TRY(MFCreateAttributes(&attrs,1));
    if(!audio) TRY(IMFAttributes_SetUINT32(attrs,&MF_SOURCE_READER_ENABLE_VIDEO_PROCESSING,1));
    negotiate(MFCreateSourceReaderFromURL(path,attrs,&r));
    TRY(IMFSourceReader_SetStreamSelection(r,MF_SOURCE_READER_ALL_STREAMS,FALSE));
    negotiate(IMFSourceReader_SetStreamSelection(r,stream,TRUE));
    TRY(MFCreateMediaType(&t));
    TRY(IMFMediaType_SetGUID(t,&MF_MT_MAJOR_TYPE,audio?&MFMediaType_Audio:&MFMediaType_Video));
    TRY(IMFMediaType_SetGUID(t,&MF_MT_SUBTYPE,audio?&MFAudioFormat_PCM:&MFVideoFormat_RGB32));
    negotiate(IMFSourceReader_SetCurrentMediaType(r,stream,NULL,t));
    TRY(IMFSourceReader_GetCurrentMediaType(r,stream,&got));
    TRY(IMFMediaType_GetGUID(got,&MF_MT_SUBTYPE,&subtype));
    if(!IsEqualGUID(&subtype,audio?&MFAudioFormat_PCM:&MFVideoFormat_RGB32)) return 1;
    if(!audio) {
        UINT64 size;
        TRY(IMFMediaType_GetUINT64(got,&MF_MT_FRAME_SIZE,&size));
        if(size!=(((UINT64)160<<32)|120)) return 1;
        IMFMediaType_GetUINT32(got,&MF_MT_DEFAULT_STRIDE,&stride);
        if((LONG)stride==-640) stride=640;
        if(stride!=640) return 1;
    } else {
        UINT32 bits,ch,rate;
        TRY(IMFMediaType_GetUINT32(got,&MF_MT_AUDIO_BITS_PER_SAMPLE,&bits));
        TRY(IMFMediaType_GetUINT32(got,&MF_MT_AUDIO_NUM_CHANNELS,&ch));
        TRY(IMFMediaType_GetUINT32(got,&MF_MT_AUDIO_SAMPLES_PER_SECOND,&rate));
        if(bits!=16 || ch!=1 || rate!=48000) { puts("UNSUPPORTED PCM layout"); return 77; }
    }
    int count=0,eos=0;
    for(int n=0;n<512;n++) {
        DWORD flags=0;
        LONGLONG ts;
        IMFSample *s=NULL;
        TRY(IMFSourceReader_ReadSample(r,stream,0,NULL,&flags,&ts,&s));
        if(flags&MF_SOURCE_READERF_ERROR) return 1;
        if(s) {
            IMFMediaBuffer *b=NULL;
            BYTE *p;
            DWORD bytes;
            TRY(IMFSample_ConvertToContiguousBuffer(s,&b));
            TRY(IMFMediaBuffer_Lock(b,&p,NULL,&bytes));
            if(audio) {
                if(!bytes || bytes%2) return 1;
                printf("AUDIO %lld %lu\n",ts,bytes);
                FILE *out=fopen("decoded.pcm","ab");
                if(!out || fwrite(p,1,bytes,out)!=bytes || fclose(out)) return 1;
            } else {
                if(bytes<stride*120) return 1;
                int id=0;
                for(int i=0;i<6;i++) {
                    BYTE *q=p+60*stride+4*(12+24*i);
                    if(q[0]>180&&q[1]>180&&q[2]>180) id|=1<<i;
                    else if(q[0]>70||q[1]>70||q[2]>70) return 1;
                }
                printf("FRAME %d %d %lld\n",count,id,ts);
            }
            count++;
            TRY(IMFMediaBuffer_Unlock(b)); IMFMediaBuffer_Release(b); IMFSample_Release(s);
        }
        if(flags&MF_SOURCE_READERF_ENDOFSTREAM) {eos=1;break;}
    }
    IMFMediaType_Release(got); IMFMediaType_Release(t); IMFSourceReader_Release(r);
    IMFAttributes_Release(attrs); TRY(MFShutdown()); CoUninitialize();
    if(!count||!eos) return 1;
    printf("EOS %d\n",count);
    return 0;
}
