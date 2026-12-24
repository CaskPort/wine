/* Fixed OSC 1.0 request/reply witness; loopback only, no application credentials. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
typedef SOCKET sock_t;
typedef int addr_len;
#define BAD_SOCKET INVALID_SOCKET
#define close_sock closesocket
#else
#include <arpa/inet.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
typedef int sock_t;
typedef socklen_t addr_len;
#define BAD_SOCKET (-1)
#define close_sock close
#endif
static size_t put_string(unsigned char *p,const char *s)
{
    size_t n=strlen(s)+1, padded=(n+3)&~(size_t)3;
    memset(p,0,padded); memcpy(p,s,n); return padded;
}
static size_t packet(unsigned char *p,const char *address,int32_t i,float f,const char *s)
{
    uint32_t bits, net; size_t n=put_string(p,address);
    n+=put_string(p+n,",ifs");
    net=htonl((uint32_t)i); memcpy(p+n,&net,4); n+=4;
    memcpy(&bits,&f,4);net=htonl(bits);memcpy(p+n,&net,4);n+=4;
    return n+put_string(p+n,s);
}
int main(int argc,char **argv)
{
    struct sockaddr_in local={0}, peer={0}, src={0};
    addr_len len=sizeof(local), srclen=sizeof(src);
    unsigned char req[64], reply[64], want[64]; size_t n,w;
    int rc=1, got; unsigned long port; char *end=NULL;
    sock_t sock=BAD_SOCKET;
    if(argc!=2 || sizeof(float)!=4)return 2;
    port=strtoul(argv[1],&end,10);if(*end || !port || port>65535)return 2;
#ifdef _WIN32
    WSADATA data;
    if(WSAStartup(MAKEWORD(2,2),&data))return 3;
#endif
    sock=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
    if(sock==BAD_SOCKET)goto done;
    local.sin_family=peer.sin_family=AF_INET;
    local.sin_addr.s_addr=peer.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    local.sin_port=0;peer.sin_port=htons((uint16_t)port);
    if(bind(sock,(struct sockaddr *)&local,sizeof(local)) ||
       getsockname(sock,(struct sockaddr *)&local,&len))goto done;
#ifdef _WIN32
    {DWORD ms=4000;if(setsockopt(sock,SOL_SOCKET,SO_RCVTIMEO,(const char *)&ms,sizeof(ms)))goto done;}
#else
    {struct timeval tv={4,0};if(setsockopt(sock,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof(tv)))goto done;}
#endif
    n=packet(req,"/cask/probe",-16909060,-0.625f,"req-7");
    w=packet(want,"/cask/ack",287454020,0.15625f,"ack-7");
    if(n!=36 || w!=36)goto done;
    printf("OSC_READY bits=%zu local=%u peer=%lu\n",sizeof(void *)*8,(unsigned)ntohs(local.sin_port),port);fflush(stdout);
    if(sendto(sock,(const char *)req,(int)n,0,(struct sockaddr *)&peer,sizeof(peer))!=(int)n)goto done;
    got=recvfrom(sock,(char *)reply,sizeof(reply),0,(struct sockaddr *)&src,&srclen);
    if(got!=(int)w || src.sin_addr.s_addr!=peer.sin_addr.s_addr || src.sin_port!=peer.sin_port || memcmp(reply,want,w))
    {puts("OSC_ACK_MISMATCH");rc=4;goto done;}
    /* Independently decode the fixed reply numeric positions. */
    {uint32_t i,b;float f;memcpy(&i,reply+20,4);memcpy(&b,reply+24,4);
     i=ntohl(i);b=ntohl(b);memcpy(&f,&b,4);
     if(i!=287454020 || f!=0.15625f){rc=4;goto done;}}
    printf("OSC_ACK_PASS bits=%zu int=287454020 float=0.15625\n",sizeof(void *)*8);rc=0;
done:
    if(sock!=BAD_SOCKET)close_sock(sock);
#ifdef _WIN32
    WSACleanup();
#endif
    return rc;
}
