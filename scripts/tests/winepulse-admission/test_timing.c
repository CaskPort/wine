#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <time.h>
/* PA public timing fields used by the exact copied helpers. Fake cached
 * data and index here are intentional; no actual PA queries or playback. */
typedef struct {
    uint64_t sink_usec,transport_usec;
    int playing,read_index_corrupt,write_index_corrupt;
    int64_t read_index,write_index,since_underrun;
} pa_timing_info;
#define eRender 0
#define eCapture 1
#include "types.inc"
struct pulse_stream {
    struct terminal_witness *terminal_witness;
    int dataflow,started,pa_started,rebase_write_index,just_underran;
    void *stream,*haptic_alsa_path;
    struct {unsigned rate;} ss;
    int64_t clock_written,clock_lastpos;
    uint64_t held_bytes,pa_held_bytes,period_bytes;
};
#define pa_frame_size(ss) ((void)(ss),4)
#define pa_stream_get_index(s) ((void)(s),7)
#define getpid() 123
#include "helpers.inc"
int main(void)
{
    struct pulse_stream s={.stream=&s,.ss={48000},.period_bytes=960,.held_bytes=960,.pa_held_bytes=0};
    pa_timing_info ti={.sink_usec=5000,.transport_usec=50,.playing=0,.read_index=100,.write_index=960,.since_underrun=-1};
    unsetenv("CASKPORT_TIMING_RECEIPT");terminal_witness_init(&s);assert(!s.terminal_witness);
    setenv("CASKPORT_TIMING_RECEIPT","not-enabled",1);terminal_witness_init(&s);assert(!s.terminal_witness);
    setenv("CASKPORT_TIMING_RECEIPT","1",1);
    s.dataflow=eCapture;terminal_witness_init(&s);assert(!s.terminal_witness);s.dataflow=eRender;
    s.haptic_alsa_path=&s;terminal_witness_init(&s);assert(!s.terminal_witness);s.haptic_alsa_path=NULL;
    terminal_witness_init(&s);struct terminal_witness *w=s.terminal_witness;assert(w&&w->seq==1&&w->index==7&&w->pid==123);
    terminal_witness_epoch(&s,TW_START_PRE);terminal_witness_request(&s);
    s.started=1;terminal_witness_note(&s,TW_START_POST,0,NULL);
    terminal_witness_write(&s,960,0,0);terminal_witness_write(&s,12,-1,0);
    terminal_witness_write(&s,8,0,1);terminal_witness_write(&s,4,-1,1);
    assert(w->io_seq==4&&w->request_io_seq==0);
    assert(w->write_ok==960&&w->write_failed==12&&w->silence_ok==8&&w->silence_failed==4);
    terminal_witness_epoch(&s,TW_STOP_PRE);terminal_witness_note(&s,TW_TIMING,1,&ti);
    assert(w->rows[w->seq-1].request_generation==1&&w->rows[w->seq-1].generation==2);
    terminal_witness_note(&s,TW_STOP_POST,0,NULL);
    terminal_witness_epoch(&s,TW_RESET_PRE);terminal_witness_note(&s,TW_RESET_POST,0,NULL);
    assert(w->seq==8);
    terminal_witness_epoch(&s,TW_RATE_PRE);s.ss.rate=44100;terminal_witness_note(&s,TW_RATE_POST,0,NULL);
    terminal_witness_request(&s);assert(w->request_io_seq==4);s.clock_written=960;s.clock_lastpos=960;s.held_bytes=0;
    terminal_witness_final(&s);terminal_witness_final(&s);assert(w->seq==11);
    for (int i=0;i<60;i++)terminal_witness_note(&s,TW_TIMING,1,&ti);
    terminal_witness_epoch(&s,TW_RELEASE);assert(w->seq==72);
    assert(w->rows[(w->seq-1)%TERMINAL_WITNESS_ROWS].event==TW_RELEASE);
    terminal_witness_dump(&s);assert(!s.terminal_witness);
    puts("ring wrap/epoch/request/unknown/counter/enabled controls passed");
    return 0;
}
