#!/usr/bin/env python3
"""Actual native Wine makedep and install generator regression; no PE linking."""
import pathlib,subprocess,tempfile,shutil,sys
from pathlib import Path
old,fixed,installer=map(lambda x:Path(x).resolve(),sys.argv[1:])
with tempfile.TemporaryDirectory() as directory:
    root=Path(directory)
    for sub in ("include","src-vrclient","dlls/generic","dlls/src-vrclient","tools/winebuild","tools/winegcc"):
        (root/sub).mkdir(parents=True,exist_ok=True)
    (root/"include/Makefile.in").touch()
    (root/"src-vrclient/Makefile.in").write_text("MODULE = vrclient.dll\nx86_64_MODULE = vrclient_x64.dll\nIMPORTS = advapi32\nSOURCES = fixture.c\n")
    (root/"dlls/generic/Makefile.in").write_text("MODULE = generic.dll\nIMPORTS = advapi32\nSOURCES = fixture.c\n")
    for sub in ("src-vrclient","dlls/generic"):(root/sub/"fixture.c").write_text("void fixture(void) {}\n")
    for p in ("src-vrclient/vrclient.spec","src-vrclient/vrclient_x64.spec","dlls/generic/generic.spec"):(root/p).write_text("@ stub fixture\n")
    for arch in ("i386","x86_64"):
        for name in ("winecrt0","compiler-rt","msvcrt","ucrtbase","kernel32","ntdll","advapi32"):
            p=root/f"wineobj/dlls/{name}/{arch}-windows/lib{name}.a";p.parent.mkdir(parents=True,exist_ok=True);p.touch()
    shutil.copy2(installer,root/"tools/install")
    for file in ("tools/winebuild/winebuild","tools/winegcc/winegcc"):(root/file).touch()
    template=f"""srcdir = {root}
objdir = {root}/wineobj
toolsdir = .
HOST_ARCH = x86_64
PE_ARCHS = i386 x86_64
i386_TARGET = i686-w64-mingw32
x86_64_TARGET = x86_64-w64-mingw32
i386_STRIP = strip
x86_64_STRIP = strip
i386_CC = cc
x86_64_CC = cc
LN_S = ln -s
SUBDIRS = {root}/src-vrclient dlls/generic
TOP_INSTALL_LIB = dlls/src-vrclient dlls/generic
all:
"""
    outputs={}
    for label,binary,x64_name in (("old",old,"vrclient.dll"),("fixed",fixed,"vrclient_x64.dll")):
        (root/"Makefile").write_text(template)
        subprocess.run([str(binary)],cwd=root,check=True,capture_output=True)
        out=(root/"Makefile").read_text();outputs[label]=out
        # Verify correct per-arch specs and external import dependencies are
        # still selected. Placeholder files are not executable/real libraries.
        assert f"dlls/src-vrclient/x86_64-windows/{x64_name}:" in out
        assert f"{root}/src-vrclient/vrclient_x64.spec" in out
        assert f"{root}/wineobj/dlls/advapi32/x86_64-windows/libadvapi32.a" in out
        assert f"{root}/wineobj/dlls/advapi32/i386-windows/libadvapi32.a" in out
        for sub,names in (("dlls/src-vrclient",("vrclient.dll",x64_name)),("dlls/generic",("generic.dll","generic.dll"))):
            for arch,name in zip(("i386","x86_64"),names):
                dest=root/sub/(arch+"-windows");dest.mkdir(parents=True,exist_ok=True)
                (dest/"fixture.o").write_text("fixture object, not PE")
                (dest/name).write_text(f"{sub} {arch} test payload, not PE\n")
        stage=root/("installed-"+label)
        # Actual generated Make recipe + actual Wine install utility. Inputs
        # are deliberately plain markers: this tests names and install rules,
        # not PE linking or module functionality.
        result=subprocess.run(["make","install-lib",f"DESTDIR={stage}","libdir=/lib","INSTALL_PROGRAM_FLAGS="],cwd=root,capture_output=True,text=True)
        assert result.returncode==0,result.stderr+result.stdout
        expected=stage/f"lib/wine/x86_64-windows/{x64_name}"
        assert expected.read_text()=="dlls/src-vrclient x86_64 test payload, not PE\n"
        assert (stage/"lib/wine/i386-windows/vrclient.dll").is_file()
        assert (stage/"lib/wine/i386-windows/generic.dll").is_file() and (stage/"lib/wine/x86_64-windows/generic.dll").is_file()
        if label=="old":assert not (stage/"lib/wine/x86_64-windows/vrclient_x64.dll").exists()
        else:assert not (stage/"lib/wine/x86_64-windows/vrclient.dll").exists()
    # Exact generated Makefile delta is only the overridden x64 name, including
    # output, all, install dependencies/recipe, cleanup/uninstall.
    assert outputs["old"].replace("x86_64-windows/vrclient.dll","x86_64-windows/vrclient_x64.dll")==outputs["fixed"]
print("Actual native makedep red→green; generated spec/import dependencies unchanged; actual Wine install places correct architecture names; generic/i386 unchanged")
