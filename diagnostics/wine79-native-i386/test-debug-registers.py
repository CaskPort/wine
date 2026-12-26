#!/usr/bin/env python3
"""Compile verbatim native i386 debug-register cache fragments and test data flow.

The helper signature and three code blocks are taken from the actual applied
source. The small ELF32 program is not a full Wine/ntdll build.
"""
from pathlib import Path
import sys,subprocess,tempfile,re
if len(sys.argv) not in (2,3) or (len(sys.argv)==3 and sys.argv[2]!="--local-compile-only"):
    raise SystemExit("usage: test-debug-registers.py SOURCE [--local-compile-only]")
source=Path(sys.argv[1])
compile_only=len(sys.argv)==3
s=(source/"dlls/ntdll/unix/signal_i386.c").read_text()
def block(start,text):
    i=text.index(start); j=text.index("{",i)
    depth=1;k=j+1
    while depth:
        if text[k]=="{":depth+=1
        if text[k]=="}":depth-=1
        k+=1
    return text[i:k]
getter=block("NTSTATUS WINAPI NtGetContextThread(",s)
init=block("void init_syscall_frame(",s)
assert "struct x86_thread_data *x86_data = x86_thread_data( data );" in getter
assert "struct x86_thread_data *thread_data = x86_thread_data( data );" in init
assert not re.search(r"x86_thread_data\(\)->",getter+init)
assert len(re.findall(r"x86_data->dr[012367]",getter))==13
assert len(re.findall(r"thread_data->dr[012367]",init))==6
assert len(re.findall(r"x86_thread_data\(\)->",s))==2 # unchanged assembly comments
helper=re.search(r"static inline struct x86_thread_data \*x86_thread_data\( struct thread_data \*data \)",s).group()
g1=block("if (self && needed_flags & CONTEXT_DEBUG_REGISTERS)",getter)
g2=block("if (context->ContextFlags & (CONTEXT_DEBUG_REGISTERS & ~CONTEXT_i386))",getter)
i1=block("if (context.ContextFlags & CONTEXT_DEBUG_REGISTERS & ~CONTEXT_i386)",init)
prefix=r'''
typedef unsigned int DWORD;
typedef int BOOL;
#define FALSE 0
#define TRUE 1
#define CONTEXT_i386 0x10000
#define CONTEXT_DEBUG_REGISTERS (CONTEXT_i386|0x10)
struct x86_thread_data {DWORD dr0,dr1,dr2,dr3,dr6,dr7;};
struct thread_data {struct x86_thread_data regs;};
typedef struct {DWORD ContextFlags,Dr0,Dr1,Dr2,Dr3,Dr6,Dr7;} CONTEXT;
'''
body='\n'+helper+' {return &data->regs;}\n'+'''
static void get(struct thread_data *data, CONTEXT *context, BOOL self, BOOL server_self)
{
 struct x86_thread_data *x86_data = x86_thread_data(data);
 DWORD needed_flags = context->ContextFlags & ~CONTEXT_i386;
 BOOL use_cached_debug_regs=FALSE;
 '''+g1+'''
 if(!self) self=server_self;
 if(self)
 {
 '''+g2+'''
 }
}
static void resume(struct thread_data *data, CONTEXT context)
{
 struct x86_thread_data *thread_data = x86_thread_data(data);
 '''+i1+'''
}
'''
main=r'''
static int test(void)
{
 struct thread_data a={{1,2,3,4,6,0x100}},b={{11,12,13,14,16,0x200}};
 CONTEXT c={CONTEXT_DEBUG_REGISTERS,21,22,23,24,26,27};
 get(&a,&c,TRUE,FALSE);
 if(c.Dr0!=1 || c.Dr1!=2 || c.Dr2!=3 || c.Dr3!=4 || c.Dr6!=6 || c.Dr7!=0x100)return 1;
 /* The actual debug register-enabled flag forces the server path; the
    independent synthetic response refreshes only the current thread. */
 a.regs.dr7=1;
 c=(CONTEXT){CONTEXT_DEBUG_REGISTERS,31,32,33,34,36,37};
 get(&a,&c,TRUE,TRUE);
 if(a.regs.dr0!=31 || a.regs.dr1!=32 || a.regs.dr2!=33 || a.regs.dr3!=34 || a.regs.dr6!=36 || a.regs.dr7!=37)return 2;
 c=(CONTEXT){CONTEXT_DEBUG_REGISTERS,41,42,43,44,46,47};
 get(&b,&c,FALSE,FALSE);
 if(b.regs.dr0!=11 || b.regs.dr1!=12 || b.regs.dr2!=13 || b.regs.dr3!=14 || b.regs.dr6!=16 || b.regs.dr7!=0x200)return 3;
 resume(&b,c);
 if(b.regs.dr0!=41 || b.regs.dr1!=42 || b.regs.dr2!=43 || b.regs.dr3!=44 || b.regs.dr6!=46 || b.regs.dr7!=47)return 4;
 c=(CONTEXT){CONTEXT_i386,51,52,53,54,56,57};
 resume(&b,c);
 get(&a,&c,TRUE,FALSE);
 if(b.regs.dr0!=41 || b.regs.dr7!=47 || a.regs.dr0!=31 || a.regs.dr7!=37)return 5;
 return 0;
}
void _start(void)
{
 int result=test();
 __asm__ volatile("int $0x80" : : "a"(1), "b"(result) : "memory");
 __builtin_unreachable();
}
'''
with tempfile.TemporaryDirectory() as w:
    w=Path(w)
    fixed=prefix+body+main
    old=prefix+body.replace("x86_data->","x86_thread_data()->").replace("thread_data->","x86_thread_data()->")+main
    args=["gcc","-m32","-std=gnu11","-ffreestanding","-fno-stack-protector","-fno-pie","-nostdlib","-no-pie","-Werror","-Wall","-Wextra"]
    (w/"old.c").write_text(old)
    r=subprocess.run(args+[str(w/"old.c"),"-o",str(w/"old")],capture_output=True,text=True)
    assert r.returncode!=0 and len(re.findall(r"error: too few arguments to function",r.stderr))==19,r.stderr
    (w/"new.c").write_text(fixed)
    subprocess.run(args+[str(w/"new.c"),"-o",str(w/"new")],check=True)
    hdr=subprocess.check_output(["readelf","-h",str(w/"new")],text=True)
    assert re.search(r"Class:\s+ELF32",hdr) and "Intel 80386" in hdr
    if compile_only:
        # Dot cloud may prohibit direct IA32 execution. Keep the exact ELF32
        # compile result separate from an actual host-native data-flow test.
        host=fixed[:fixed.index("void _start(void)")]+ "int main(void) {return test();}\n"
        (w/"host.c").write_text(host)
        subprocess.run(["gcc","-std=gnu11","-Werror","-Wall","-Wextra",str(w/"host.c"),"-o",str(w/"host")],check=True)
        subprocess.run([str(w/"host")],check=True,timeout=5)
        print("NATIVE_I386_DEBUG_REGISTER_COMPILE_PASS old-19-errors fixed-ELF32; host-native-data-flow PASS; native-ELF32-runtime NOT_RUN")
    else:
        subprocess.run([str(w/"new")],check=True,timeout=5)
        print("NATIVE_I386_DEBUG_REGISTER_EXTRACTED_PASS old-19-compile-errors fixed-ELF32-data-flow")
