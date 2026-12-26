#!/usr/bin/env python3
"""Native i386 early-TEB linkage: compile the exact conditional, no fake PE claims."""
from pathlib import Path
import re,subprocess,tempfile,sys
source=Path(sys.argv[1] if len(sys.argv)>1 else '.')
loader=(source/'dlls/ntdll/unix/loader.c').read_text()
guard=re.search(r'(?m)^#if defined\(__x86_64__\)\s*\n    set_thread_teb\( data->teb \);\n#endif$',loader)
assert guard and loader.count('set_thread_teb( data->teb );')==1
old=guard.group().replace('#if defined(__x86_64__)','#if defined(__x86_64__) || defined(__i386__)')
new=guard.group()
# Actual architecture implementation and order, distinct from linkage oracle.
i386=(source/'dlls/ntdll/unix/signal_i386.c').read_text()
x64=(source/'dlls/ntdll/unix/signal_x86_64.c').read_text()
env=(source/'dlls/ntdll/unix/env.c').read_text()
assert not re.search(r'(?m)^void set_thread_teb\(',i386)
assert re.search(r'(?m)^void set_thread_teb\( TEB \*teb \)\n\{\n    arch_prctl\( ARCH_SET_GS, teb \);',x64)
assert 'ldt_set_fs( thread_data->fs, teb );' in i386
assert loader.index('set_thread_teb( data->teb );')<loader.index('init_startup_info();',loader.index('static void start_main_thread(void)'))
assert 'virtual_alloc_first_teb();' in env
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)
    for arch,flag,emulation in [('i386','-m32','elf_i386'),('x64','-m64','elf_x86_64')]:
        objects=[]
        for name,block in [('old',old),('new',new)]:
            p=path/f'{arch}-{name}.c';o=p.with_suffix('.o')
            p.write_text('extern void set_thread_teb(void *);\nstruct thread_data {void *teb;};\nvoid start(struct thread_data *data){\n'+block+'\n}\n')
            subprocess.run(['gcc',flag,'-O2','-fPIC','-ffreestanding','-c',str(p),'-o',str(o)],check=True)
            undef=subprocess.check_output(['nm','-u',str(o)],text=True)
            has=bool(re.search(r'\bU set_thread_teb$',undef,re.M))
            assert has==(arch=='x64' or name=='old'),(arch,name,undef)
            if arch=='i386':
                result=subprocess.run(['ld','-m',emulation,'-shared','--no-undefined',str(o),'-o',str(o.with_suffix('.so'))],capture_output=True,text=True)
                assert (result.returncode!=0)==(name=='old')
                if name=='old':assert 'set_thread_teb' in result.stderr
                else:
                    hdr=subprocess.check_output(['readelf','-h',str(o.with_suffix('.so'))],text=True)
                    assert re.search(r'Class:\s+ELF32',hdr) and 'Intel 80386' in hdr
            objects.append(o)
        if arch=='x64':
            # Same x64 machine code, relocation and symbol table: source guard only changed i386.
            a,b=[subprocess.check_output(['objdump','-dr',str(o)],text=True).split('Disassembly of section .text:',1)[1] for o in objects]
            assert a==b
print('NATIVE_TEB_EXTRACTED_LINK_PASS old-i386-red new-i386-green x64-identical')
