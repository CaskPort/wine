"""Extend the existing bounded stderr filter with sanitized process lifecycle events."""
import hashlib,re,threading
import idle_stream
START=re.compile(rb'([0-9a-f]+): init_first_thread\( unix_pid=(\d+), unix_tid=(\d+), .* \)')
REPLY=re.compile(rb'([0-9a-f]+): init_first_thread\(\) = 0 \{ pid=([0-9a-f]+), tid=([0-9a-f]+), .* \}')
TERM=re.compile(rb'([0-9a-f]+): terminate_process\( handle=(0000|ffffffff), exit_code=(\d+) \)')
TERM_REPLY=re.compile(rb'([0-9a-f]+): terminate_process\(\) = 0 \{ self=1, exit_code=(\d+) \}')
DIED=re.compile(rb'([0-9a-f]+): \*process killed\*')
SET=re.compile(rb'([0-9a-f]+): set_user_object_info\( handle=[0-9a-f]+, flags=00000004, obj_flags=[0-9a-f]+, close_timeout=([^ ]+) \)')
SET_REPLY=re.compile(rb'([0-9a-f]+): set_user_object_info\(\) = 0 \{ is_desktop=1, .* \}')
CAP=4096
class Filter(idle_stream.Filter):
    def __init__(self):
        super().__init__();self.events=[];self.pending={};self.pending_term={};self.pending_set={}
    def add(self,*row):
        if len(self.events)>=CAP:self.fail('process lifecycle event cap')
        else:self.events.append(list(row))
    def finish_line(self):
        if not self.overlong:
            line=bytes(self.line)
            m=START.fullmatch(line)
            if m:
                t=int(m[1],16);p=int(m[2]);u=int(m[3])
                if p==u and p>0:self.pending[t]=p
            elif (m:=REPLY.fullmatch(line)):
                t=int(m[1],16);p=int(m[2],16);tid=int(m[3],16)
                if t==tid and t in self.pending:self.add('map',p,t,self.pending.pop(t))
            elif (m:=TERM.fullmatch(line)):
                self.pending_term[int(m[1],16)]=(m[2].decode(),int(m[3]))
            elif (m:=TERM_REPLY.fullmatch(line)):
                t=int(m[1],16);v=self.pending_term.pop(t,None)
                if v and v[1]==int(m[2]):self.add('self_exit',t,v[0],v[1])
            elif (m:=DIED.fullmatch(line)):
                self.add('died',int(m[1],16))
            elif (m:=SET.fullmatch(line)):
                self.pending_set[int(m[1],16)]=m[2].decode()
            elif (m:=SET_REPLY.fullmatch(line)):
                t=int(m[1],16);v=self.pending_set.pop(t,None)
                if v is not None:self.add('set_timeout',t,v)
        super().finish_line()
    def snapshot(self):
        selected,r=super().snapshot();r['process_events']=[x[:] for x in self.events]
        return selected,r
class Capture(idle_stream.Capture):
    def __init__(self,pipe):
        self.pipe=pipe;self.lock=threading.Lock();self.filter=Filter()
        self.thread=threading.Thread(target=self.drain,daemon=True);self.thread.start()
