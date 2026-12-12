"""Private D-Bus / PTY launcher integration. No system desktop."""
import argparse
import asyncio
import errno
import os
import pathlib
import pty
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib

from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus

ID = 'io.github.CaskPort.WineSnapshotRust'
SERVICE = 'org.freedesktop.portal.Desktop'
BASE = '/org/freedesktop/portal/desktop'
REGISTRY = 'org.freedesktop.host.portal.Registry'
SHOT = 'org.freedesktop.portal.Screenshot'
REQUEST = 'org.freedesktop.portal.Request'

def png(path, width, height, color):
    def chunk(kind, body):
        return (struct.pack('>I', len(body)) + kind + body +
                struct.pack('>I', zlib.crc32(kind + body)))
    row = bytes.fromhex(color) * width
    path.write_bytes(b'\x89PNG\r\n\x1a\n' +
        chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0)) +
        chunk(b'IDAT',zlib.compress((b'\x00' + row)*height)) +
        chunk(b'IEND',b''))

class Terminal:
    def __init__(self, executable, env, args):
        self.master, slave = pty.openpty()
        def controlling_tty():
            import fcntl, termios
            os.setsid()
            fcntl.ioctl(0,termios.TIOCSCTTY,0)
        self.process = subprocess.Popen([executable, *args],preexec_fn=controlling_tty,env=env,stdin=slave,stdout=slave,stderr=slave)
        os.close(slave)
        os.set_blocking(self.master,False)
        self.log = ''
    async def wait(self, text, seconds=40):
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            try:
                self.log += os.read(self.master,65536).decode(errors='replace')
            except BlockingIOError:
                pass
            except OSError as exc:
                if exc.errno!=errno.EIO:raise
            self.log=re.sub(r"\x1b\[[?0-9;]*[a-zA-Z]", "",self.log.replace("\x1b[1C"," "))
            if text in self.log:
                return
            if self.process.poll() is not None:
                break
            await asyncio.sleep(.015)
        raise AssertionError(self.log + f'\nmissing {text}')
    def send(self, command):
        os.write(self.master,(command+'\n').encode())
    async def finish(self, expected=0):
        until=time.monotonic()+25
        while time.monotonic()<until:
            try:
                self.log += os.read(self.master,65536).decode(errors='replace')
            except BlockingIOError:
                pass
            except OSError as exc:
                if exc.errno!=errno.EIO:raise
                if self.process.poll() is not None:break
            await asyncio.sleep(.05)
        assert self.process.poll()==expected, (self.process.poll(),self.log)
    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        os.close(self.master)

async def test(args):
    with tempfile.TemporaryDirectory(prefix='cp-rust-') as name:
        root=pathlib.Path(name)
        width,height=(1280,720) if args.wine else (32,16)
        env=dict(os.environ,XDG_DATA_HOME=str(root/'data'),XDG_CONFIG_HOME=str(root/'config'),
                 WAYLAND_DISPLAY=os.environ.get('WAYLAND_DISPLAY','unused'),
                 WINEDEBUG='-all',WINEDLLOVERRIDES='mscoree,mshtml=')
        env.pop('DISPLAY',None)
        env.pop('CP_FRAME_ONCE',None)
        executable=pathlib.Path(args.binary).resolve()
        if args.wine:
            runtime,prefix=map(pathlib.Path,(args.wine,args.prefix))
            clients=list(map(pathlib.Path,args.clients))
        else:
            runtime,prefix=root/'runtime',root/'prefix'
            (runtime/'bin').mkdir(parents=True)
            prefix.mkdir()
            (prefix/'system.reg').touch()
            subprocess.run(['cc','-Wall','-Werror',str(pathlib.Path(__file__).with_name('reader.c')),'-o',runtime/'bin/wine'],check=True)
            (runtime/'bin/wineserver').touch()
            client=root/'reader.exe'
            client.write_bytes(b'MZ'+bytes(4094))
            clients=[client]
        async def entry(command,*options):
            term=Terminal(executable,env,[command,*map(str,options)])
            try:
                if command=='enroll':
                    await term.wait('YES'); term.send('YES')
                await term.finish()
            finally:
                term.close()

        registered=set()
        calls=[]
        prompts=[]
        permission='unset'
        queue=[]
        bus=await MessageBus().connect()
        await bus.request_name(SERVICE)
        def handle(msg):
            nonlocal permission
            if msg.message_type!=MessageType.METHOD_CALL:return
            if msg.interface==REGISTRY and msg.member=='Register':
                assert msg.body==[ID,{}] and msg.sender not in registered
                registered.add(msg.sender)
                return Message.new_method_return(msg)
            if msg.interface=='org.freedesktop.DBus.Properties' and msg.member=='Get':
                assert msg.sender in registered and msg.body==[SHOT,'version']
                return Message.new_method_return(msg,'v',[Variant('u',2)])
            if msg.interface==REQUEST and msg.member=='Close':
                return Message.new_method_return(msg)
            if msg.interface!=SHOT or msg.member!='Screenshot':return
            assert msg.sender in registered and not msg.body[1]['interactive'].value
            if permission=='unset':
                prompts.append(ID)
                permission='yes'
            action=queue.pop(0)
            calls.append(action)
            token=msg.body[1]['handle_token'].value
            path=BASE+'/request/'+msg.sender[1:].replace('.','_')+'/'+token
            index=len(calls)
            file=root/f'frame{index}.png'
            success=action not in ('declined','hang')
            if success:
                png(file,width,height,action if action!='stale' else '123456')
                if action=='stale':os.utime(file,(1,1))
            if action!='hang':
                signal=Message.new_signal(path,REQUEST,'Response','ua{sv}',[0 if success else 1,
                    {'uri':Variant('s',file.as_uri())} if success else {}])
                asyncio.get_running_loop().call_soon(bus.send,signal)
            return Message.new_method_return(msg,'o',[path])
        bus.add_message_handler(handle)
        await entry('install-identity')
        await entry('check')
        for client in clients:
            options=[runtime,prefix,client,width,height]
            count=len(calls)
            await entry('launch',runtime,prefix,client)
            assert len(calls)==count
            await entry('enroll',client)
            term=Terminal(executable,env,['snapshot',*map(str,options)])
            try:
                queue.append('ff0000')
                await term.wait('CAPTURE'); term.send('CAPTURE')
                await term.wait('frame ff0000')
                assert len(re.findall('画像FDを送信しました',term.log))==1
                await term.finish()
            finally:term.close()

            term=Terminal(executable,env,['compat',*map(str,options)])
            try:
                await term.wait('COMPAT'); term.send('COMPAT')
                await term.wait('互換モード有効')
                count=len(calls)
                await asyncio.sleep(.15)
                assert len(calls)==count
                for action,expected in [('00ff00','frame 00ff00'),('112233','frame 112233'),
                                         ('declined','cancelled'),('stale','stale or unsupported')]:
                    queue.append(action)
                    term.send('c')
                    await term.wait(expected)
                    await asyncio.sleep(1.14)
                queue.append('hang');term.send('c')
                for _ in range(100):
                    if calls[-1]=='hang':break
                    await asyncio.sleep(.02)
                assert calls[-1]=='hang'
                term.send('q')
                await term.wait('互換モード停止')
                term.send('c')
                await term.finish()
                assert not queue and len(calls)==count+5
                assert len(re.findall('画像FDを送信しました',term.log))==2
                print('received:',re.findall(r'frame [0-9a-f]+ pid [0-9]+',term.log))
                print(client.name, 'default-off, two fresh frames, decline, stale, stop, late command rejected')
            finally:term.close()
        assert prompts==[ID],prompts
        if not args.wine:
            client.write_bytes(b'MZ'+bytes([1])*4094)
            count=len(calls)
            term=Terminal(executable,env,['snapshot',*map(str,options)])
            try:
                await term.wait('再登録')
                await term.finish(1)
                assert len(calls)==count
            finally:term.close()
        print('PASS scoped mock reuse, no capture in check/off, immutable input')
        bus.disconnect()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('binary')
    parser.add_argument('--wine')
    parser.add_argument('--prefix')
    parser.add_argument('--clients',nargs='+')
    args=parser.parse_args()
    asyncio.run(test(args))
