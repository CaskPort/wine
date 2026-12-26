"""Bounded streaming WineServer lifecycle log: never retain raw request traces."""
import hashlib,os,re,threading
import history
CHUNK=65536
LINE_CAP=8192
SELECTED_CAP=65536
RAW_CAP=512*1024**2
CRASH=history.CRASH.encode()
MARKER=re.compile(rb'wineserver: (?:starting \(pid=[0-9]+\)|shutting down|exiting \(pid=[0-9]+\))')

class Filter:
    def __init__(self,raw_cap=RAW_CAP):
        self.raw_cap=raw_cap;self.raw_bytes=0;self.digest=hashlib.sha256()
        self.line=bytearray();self.overlong=False;self.long_lines=0;self.lines=0
        self.selected=bytearray();self.markers=0;self.tail=b'';self.crash=False
        self.error=None;self.eof=False

    def fail(self,why):
        if self.error is None:self.error=why

    def feed(self,data):
        self.raw_bytes+=len(data)
        if self.raw_bytes>self.raw_cap:
            # Drain the pipe, but do not accept incomplete accounting or
            # grow storage after an explicit safety limit.
            self.fail('raw stream byte cap exceeded')
            return
        self.digest.update(data)
        joined=self.tail+data
        if CRASH in joined:self.crash=True
        self.tail=joined[-(len(CRASH)-1):]
        for i,part in enumerate(data.split(b'\n')):
            if i:
                self.finish_line()
            if self.overlong:continue
            if len(self.line)+len(part)>LINE_CAP:
                self.line.clear();self.overlong=True
            else:self.line.extend(part)

    def finish_line(self):
        self.lines+=1
        if self.overlong:
            self.long_lines+=1
        else:
            line=bytes(self.line)
            if MARKER.fullmatch(line):
                if len(self.selected)+len(line)+1>SELECTED_CAP:
                    self.fail('lifecycle marker budget exceeded')
                else:
                    self.selected.extend(line+b'\n');self.markers+=1
        self.line.clear();self.overlong=False

    def finish(self):
        # A trailing unterminated fragment is never a complete marker.
        self.eof=True

    def snapshot(self):
        return bytes(self.selected),dict(raw_bytes=self.raw_bytes,raw_sha256=self.digest.hexdigest() if self.error is None else None,
               complete_lines=self.lines,long_lines_discarded=self.long_lines,selected_markers=self.markers,
               selected_sha256=hashlib.sha256(self.selected).hexdigest(),selected_bytes=len(self.selected),
               source_sigsegv_message=self.crash,eof=self.eof,error=self.error)

class Capture:
    def __init__(self,pipe):
        self.pipe=pipe;self.lock=threading.Lock();self.filter=Filter()
        self.thread=threading.Thread(target=self.drain,daemon=True)
        self.thread.start()

    def drain(self):
        try:
            while True:
                raw=os.read(self.pipe.fileno(),CHUNK)
                with self.lock:
                    if not raw:self.filter.finish();break
                    self.filter.feed(raw)
        except OSError as e:
            with self.lock:self.filter.fail('stream read '+type(e).__name__)
        finally:self.pipe.close()

    def snapshot(self):
        with self.lock:return self.filter.snapshot()

    def join(self,timeout):
        self.thread.join(timeout)
        return not self.thread.is_alive()
