// Adapted #67 PE32/PE64 DirectShow diagnostic for a deterministic local MPEG program stream.
// No Steam, network, custom codecs, Wine code, default renderer.
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <dshow.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>

/* Deprecated qedit interfaces are not included in every Windows SDK. ABI:
   Wine include/qedit.idl and dlls/qedit/qedit_classes.idl at the tested pin. */
static const GUID grabber_class = {0xc1f400a0,0x3f08,0x11d3,{0x9f,0xb,0,0x60,8,3,0x9e,0x37}};
static const GUID null_class = {0xc1f400a4,0x3f08,0x11d3,{0x9f,0xb,0,0x60,8,3,0x9e,0x37}};
static const GUID grabber_iid = {0x6b652fff,0x11fe,0x4fce,{0x92,0xad,2,0x66,0xb5,0xd7,0xc7,0x8f}};
static const GUID callback_iid = {0x0579154a,0x2b53,0x4994,{0xb0,0xd0,0xe7,0x73,0x14,0x8e,0xff,0x85}};
typedef struct Observer Observer;
typedef struct {
    HRESULT (WINAPI *qi)(Observer *, REFIID, void **);
    ULONG (WINAPI *add)(Observer *);
    ULONG (WINAPI *release)(Observer *);
    HRESULT (WINAPI *sample)(Observer *, double, IMediaSample *);
    HRESULT (WINAPI *buffer)(Observer *, double, BYTE *, LONG);
} ObserverOps;
struct Observer {
    const ObserverOps *ops;
    LONG refs;
    int video;
    LONG samples, advances, bad, red, blue, changes, peak;
    LONGLONG last, first;
};
typedef struct Grab Grab;
typedef struct {
    HRESULT (WINAPI *qi)(Grab *, REFIID, void **);
    ULONG (WINAPI *add)(Grab *);
    ULONG (WINAPI *release)(Grab *);
    HRESULT (WINAPI *one)(Grab *, BOOL);
    HRESULT (WINAPI *set)(Grab *, const AM_MEDIA_TYPE *);
    HRESULT (WINAPI *get)(Grab *, AM_MEDIA_TYPE *);
    HRESULT (WINAPI *buffer)(Grab *, BOOL);
    HRESULT (WINAPI *current)(Grab *, LONG *, LONG *);
    HRESULT (WINAPI *current_sample)(Grab *, IMediaSample **);
    HRESULT (WINAPI *callback)(Grab *, Observer *, LONG);
} GrabOps;
struct Grab { const GrabOps *ops; };
static ULONG WINAPI add(Observer *o) { return InterlockedIncrement(&o->refs); }
static ULONG WINAPI release(Observer *o) { return InterlockedDecrement(&o->refs); }
static HRESULT WINAPI qi(Observer *o, REFIID id, void **p) {
    if (!p) return E_POINTER;
    *p = NULL;
    if (!IsEqualGUID(id, &IID_IUnknown) && !IsEqualGUID(id, &callback_iid)) return E_NOINTERFACE;
    add(o); *p = o; return S_OK;
}
static HRESULT WINAPI buffer(Observer *o, double t, BYTE *p, LONG n) {
    (void)o; (void)t; (void)p; (void)n; return E_NOTIMPL;
}
static HRESULT WINAPI sample(Observer *o, double clock, IMediaSample *s) {
    REFERENCE_TIME t, end;
    BYTE *p = NULL;
    LONG n = IMediaSample_GetActualDataLength(s);
    (void)clock;
    if (n <= 0 || n > IMediaSample_GetSize(s) || FAILED(IMediaSample_GetPointer(s,&p)) ||
        !p || FAILED(IMediaSample_GetTime(s,&t,&end))) { o->bad++; return S_OK; }
    if (o->samples == 0) o->first=t;
    else if (t > o->last) o->advances++;
    else if (t < o->last) o->bad++;
    o->last=t; o->samples++;
    if (o->video) {
        if (n < 160*120*4) { o->bad++; return S_OK; }
        int id=0;
        for(int i=0;i<6;i++) {
            BYTE *pixel=p+4*(60*160+12+24*i);
            if(pixel[0]>180 && pixel[1]>180 && pixel[2]>180) id|=1<<i;
            else if(pixel[0]>70 || pixel[1]>70 || pixel[2]>70) o->bad++;
        }
        printf("QUARTZ_FRAME index=%ld id=%d pts=%lld end=%lld\n",o->samples-1,id,t,end);
        p += 4*(60*160+156);
        if (p[2]>160 && p[0]<70 && p[1]<70) o->red++;
        if (p[0]>160 && p[2]<70 && p[1]<70 && o->red>=5) o->blue++;
    } else {
        if (n%2) { o->bad++; return S_OK; }
        int prev=0;
        for (LONG i=0; i<n; i+=2) {
            int v=(int16_t)(p[i]|(p[i+1]<<8));
            if (abs(v)>o->peak) o->peak=abs(v);
            if (v>100 && prev<0) o->changes++;
            if (abs(v)>100) prev=v;
        }
    }
    return S_OK;
}
static const ObserverOps ops={qi,add,release,sample,buffer};
static Observer video={.ops=&ops,.refs=1,.video=1}, audio={.ops=&ops,.refs=1};
static IGraphBuilder *graph;
static void fail(const char *at, int line, HRESULT hr) {
    printf("QUARTZ_FAIL line=%d phase=%s hr=0x%08lx\n",line,at,(unsigned long)hr);
    fflush(stdout); ExitProcess(2);
}
#define OK(call) do { HRESULT h_=(call); if(FAILED(h_))fail(#call,__LINE__,h_); } while (0)
#define MUST(call) do { if(!(call))fail(#call,__LINE__,E_FAIL); } while (0)
static IBaseFilter *filter(REFCLSID id, const WCHAR *name) {
    IBaseFilter *f=NULL;
    OK(CoCreateInstance(id,NULL,CLSCTX_INPROC_SERVER,&IID_IBaseFilter,(void**)&f));
    OK(IGraphBuilder_AddFilter(graph,f,name));
    return f;
}
static void clear_type(AM_MEDIA_TYPE *t) {
    CoTaskMemFree(t->pbFormat);
    if (t->pUnk) IUnknown_Release(t->pUnk);
}
static IPin *pin(IBaseFilter *f, PIN_DIRECTION dir, const GUID *major) {
    IEnumPins *it=NULL; IPin *p=NULL;
    OK(IBaseFilter_EnumPins(f,&it));
    while (IEnumPins_Next(it,1,&p,NULL)==S_OK) {
        PIN_DIRECTION d;
        OK(IPin_QueryDirection(p,&d));
        if (dir==d) {
            int found=!major;
            if (major) {
                IEnumMediaTypes *mts=NULL; AM_MEDIA_TYPE *mt=NULL;
                OK(IPin_EnumMediaTypes(p,&mts));
                while (IEnumMediaTypes_Next(mts,1,&mt,NULL)==S_OK) {
                    found=IsEqualGUID(&mt->majortype,major);
                    clear_type(mt); CoTaskMemFree(mt);
                    if (found) break;
                }
                IEnumMediaTypes_Release(mts);
            }
            if (found) { IEnumPins_Release(it); return p; }
        }
        IPin_Release(p);
    }
    fail("missing_pin",__LINE__,E_FAIL); return NULL;
}
static void wire(IBaseFilter *a, IBaseFilter *b, const GUID *major) {
    IPin *out=pin(a,PINDIR_OUTPUT,major), *in=pin(b,PINDIR_INPUT,NULL);
    OK(IGraphBuilder_ConnectDirect(graph,out,in,NULL));
    IPin_Release(out); IPin_Release(in);
}
static BOOL automatic;
static void branch(IBaseFilter *splitter, Observer *o) {
    const int v=o->video;
    IBaseFilter *dec=automatic?NULL:filter(v?&CLSID_CMpegVideoCodec:&CLSID_CMpegAudioCodec,v?L"Video":L"Audio");
    IBaseFilter *tap=filter(&grabber_class,v?L"Video tap":L"Audio tap");
    IBaseFilter *sink=filter(&null_class,v?L"Video sink":L"Audio sink");
    AM_MEDIA_TYPE want={0}, got={0}; Grab *g=NULL;
    want.majortype=v?MEDIATYPE_Video:MEDIATYPE_Audio;
    want.subtype=v?MEDIASUBTYPE_RGB32:MEDIASUBTYPE_PCM;
    want.formattype=v?FORMAT_VideoInfo:FORMAT_WaveFormatEx;
    OK(IBaseFilter_QueryInterface(tap,&grabber_iid,(void**)&g));
    OK(g->ops->set(g,&want));
    if (automatic) {
        IPin *out=pin(splitter,PINDIR_OUTPUT,NULL), *in=pin(tap,PINDIR_INPUT,NULL);
        HRESULT hr=IGraphBuilder_Connect(graph,out,in);
        if (hr==VFW_E_CANNOT_CONNECT || hr==VFW_E_NO_ACCEPTABLE_TYPES) {
            printf("UNSUPPORTED connect %08lx\n",(unsigned long)hr); ExitProcess(77);
        }
        OK(hr); IPin_Release(out); IPin_Release(in);
    } else { wire(splitter,dec,&want.majortype); wire(dec,tap,NULL); }
    wire(tap,sink,NULL);
    OK(g->ops->get(g,&got));
    MUST(IsEqualGUID(&got.majortype,&want.majortype) && IsEqualGUID(&got.subtype,&want.subtype) &&
         IsEqualGUID(&got.formattype,&want.formattype) && got.pbFormat);
    if (v) {
        MUST(got.cbFormat>=sizeof(VIDEOINFOHEADER));
        BITMAPINFOHEADER *b=&((VIDEOINFOHEADER*)got.pbFormat)->bmiHeader;
        MUST(b->biWidth==160 && (b->biHeight==120||b->biHeight==-120) && b->biBitCount==32);
    } else {
        MUST(got.cbFormat>=16);
        WAVEFORMATEX *w=(WAVEFORMATEX*)got.pbFormat;
        MUST(w->wFormatTag==WAVE_FORMAT_PCM && w->nChannels==1 && w->wBitsPerSample==16 && w->nSamplesPerSec==44100);
    }
    clear_type(&got);
    OK(g->ops->callback(g,o,0)); g->ops->release(g);
    IBaseFilter_Release(sink); IBaseFilter_Release(tap); if(dec) IBaseFilter_Release(dec);
}
int main(int argc, char **argv) {
    automatic=argc>1;
    WCHAR filename[MAX_PATH]=L"fixture.mpg";
    if(automatic && !MultiByteToWideChar(CP_UTF8,0,argv[1],-1,filename,MAX_PATH)) return 2;
    IMediaControl *ctrl=NULL; IMediaEvent *events=NULL; IFileSourceFilter *loader=NULL;
    LONG code=0; WCHAR path[MAX_PATH];
    setvbuf(stdout,NULL,_IONBF,0);
    OK(CoInitializeEx(NULL,COINIT_MULTITHREADED));
    OK(CoCreateInstance(&CLSID_FilterGraph,NULL,CLSCTX_INPROC_SERVER,&IID_IGraphBuilder,(void**)&graph));
    IBaseFilter *source=filter(&CLSID_AsyncReader,L"Source"), *split=automatic?NULL:filter(&CLSID_MPEG1Splitter,L"Splitter");
    OK(IBaseFilter_QueryInterface(source,&IID_IFileSourceFilter,(void**)&loader));
    DWORD chars=GetFullPathNameW(filename,MAX_PATH,path,NULL);
    MUST(chars && chars<MAX_PATH);
    OK(IFileSourceFilter_Load(loader,path,NULL)); IFileSourceFilter_Release(loader);
    if(automatic) { split=source; IBaseFilter_AddRef(split); } else wire(source,split,NULL);
    branch(split,&video); if(!automatic) branch(split,&audio);
    OK(IGraphBuilder_QueryInterface(graph,&IID_IMediaControl,(void**)&ctrl));
    OK(IGraphBuilder_QueryInterface(graph,&IID_IMediaEvent,(void**)&events));
    printf("PHASE RUN_BEGIN\n");
    OK(IMediaControl_Run(ctrl));
    printf("PHASE RUN_END\nPHASE WAIT_BEGIN\n");
    ULONGLONG start=GetTickCount64();
    HRESULT result=IMediaEvent_WaitForCompletion(events,15000,&code);
    printf("PHASE WAIT_END hr=0x%08lx event=%ld elapsed=%llu\n",
           (unsigned long)result,code,(unsigned long long)(GetTickCount64()-start));
    printf("PHASE STOP_BEGIN\n");
    OK(IMediaControl_Stop(ctrl));
    printf("PHASE STOP_END\n");
    printf("QUARTZ_OBS event=%ld video=%ld vad=%ld vspan=%lld badv=%ld red=%ld blue=%ld audio=%ld aad=%ld aspan=%lld bada=%ld peak=%ld rising=%ld\n",
           code,video.samples,video.advances,video.last-video.first,video.bad,video.red,video.blue,
           audio.samples,audio.advances,audio.last-audio.first,audio.bad,audio.peak,audio.changes);
    MUST(result==S_OK && code==EC_COMPLETE);
    printf("PHASE RELEASE_BEGIN\n");
    IMediaEvent_Release(events); IMediaControl_Release(ctrl); IBaseFilter_Release(split);
    IBaseFilter_Release(source); IGraphBuilder_Release(graph); CoUninitialize();
    printf("PHASE RELEASE_END\n");
    return 0;
}
