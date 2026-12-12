#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

static int verify(HDC src, int bottom)
{
    int w=GetSystemMetrics(SM_CXSCREEN), h=GetSystemMetrics(SM_CYSCREEN), err=0;
    BITMAPINFO bi={0};
    DWORD *p=NULL,*q=NULL;
    bi.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
    bi.bmiHeader.biWidth=w;
    bi.bmiHeader.biHeight=bottom?h:-h;
    bi.bmiHeader.biPlanes=1;
    bi.bmiHeader.biBitCount=32;
    HDC dst=CreateCompatibleDC(src), mem=CreateCompatibleDC(src);
    HBITMAP bmp=CreateDIBSection(src,&bi,DIB_RGB_COLORS,(void**)&p,NULL,0);
    HBITMAP other=CreateDIBSection(src,&bi,DIB_RGB_COLORS,(void**)&q,NULL,0);
    if (!bmp || !dst || !other || !mem || w!=1280 || h!=720) return 2;
    HGDIOBJ old=SelectObject(dst,bmp), old_mem=SelectObject(mem,other);
    for(int i=0;i<w*h;i++)q[i]=(i&1)?0x123456:0xabcdef;
    if (!BitBlt(dst,0,0,w,h,mem,0,0,SRCCOPY)) return 4;
    GdiFlush();
    for(int i=0;i<w*h;i++)if((p[i]&0xffffff)!=q[i])return 5;
    for(int k=0;k<2;k++){
        memset(p,0x55,w*h*4);
        BOOL ok=BitBlt(dst,0,0,w,h,src,0,0,SRCCOPY);
        GdiFlush();
        unsigned match=0, white=0, hash=2166136261u;
        for(int y=0;y<h;y++)for(int x=0;x<w;x++){
            DWORD rgb=p[(bottom?h-1-y:y)*w+x]&0xffffff;
            match+=(rgb==(((x/80+y/90)&1)?0xff00:0xff0000));
            white+=(rgb==0xffffff);
            hash=(hash^rgb)*16777619u;
        }
        printf("read=%d ok=%d pattern=%u white=%u hash=%08x\n",k,ok,match,white,hash);
        if (!ok)err=6;
    }
    SelectObject(dst,old);
    SelectObject(mem,old_mem);
    DeleteObject(bmp);DeleteDC(dst);
    DeleteObject(other);DeleteDC(mem);
    return err;
}
