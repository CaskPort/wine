"""Pure oracle negative/positive controls; no actual Wine starts locally."""
import copy,unittest
import idle_oracle as oracle,history
OWNER=dict(pid=17,start='42',prefix=[1,2],tracer_pid=0)
HELD=dict(identity=[1,2],lock='HELD',owner=17,servers=[dict(pid=17,start='42',staged=True,tracer_pid=0)],clients=9,unknown=[])
FREE=dict(identity=[1,2],lock='FREE',owner=None,servers=[],clients=0,unknown=[])
H={n:dict(present=True,stable=True,header=True,win64=True,size=13,sha256=str(i)*64) for i,n in enumerate(history.HIVES,1)}
LOG=b'wineserver: starting (pid=17)\nwineserver: shutting down\nwineserver: exiting (pid=17)\n'
def fixture():
    return [dict(elapsed=i,process=copy.deepcopy(s),hives=copy.deepcopy(H),crash=False) for i,s in enumerate((HELD,FREE,FREE))]
class Idle(unittest.TestCase):
    def test_routes(self):
        rows=fixture()
        self.assertEqual(oracle.verdict('ordinary',OWNER,rows,0),'NO_REQUEST_RELEASE_VALID_HIVES_EXIT_CODE_UNKNOWN')
        self.assertEqual(oracle.verdict('foreground_idle45',OWNER,rows,0,17,0,LOG),'FOREGROUND_IDLE45_EXIT0_VALID_HIVES')
        self.assertEqual(oracle.verdict('ordinary',OWNER,rows[:1]*2,0),'HELD_VALID_AT_BOUND')
    def test_crash_or_owner(self):
        for mutation in ('crash','unknown','replacement','resumed'):
            x=fixture()
            if mutation=='crash':x[1]['crash']=True
            elif mutation=='unknown':x[1]['process']['unknown']=[dict(pid=9)]
            elif mutation=='replacement':x[0]['process']['servers'][0]['start']='other'
            else:x[2]['process']=HELD
            want='SOURCE_SIGSEGV_MESSAGE_OBSERVED' if mutation=='crash' else 'OWNER_NOT_PROVEN'
            self.assertEqual(oracle.verdict('ordinary',OWNER,x,0),want)
    def test_missing_unstable_and_live_client(self):
        for x in ('missing','changed','client'):
            rows=fixture()
            if x=='missing':rows[-1]['hives']['system.reg']['present']=False
            elif x=='changed':rows[-1]['hives']['user.reg']['sha256']='f'*64
            else:rows[-1]['process']['clients']=1
            self.assertEqual(oracle.verdict('ordinary',OWNER,rows,0),'OWNER_NOT_PROVEN' if x=='client' else 'RELEASED_HIVES_MISSING_OR_UNSTABLE')
    def test_fg_receipt(self):
        rows=fixture()
        for rc,log,want in ((2,LOG,'FOREGROUND_NONZERO_EXIT'),(None,LOG,'FOREGROUND_EXIT_STATUS_MISSING'),
                (0,LOG.replace(b'shutting down',b'kill'),'FOREGROUND_IDLE_TRACE_INCOMPLETE'),
                (0,LOG.replace(b'exiting (pid=17)',b'exiting (pid=18)'),'FOREGROUND_IDLE_TRACE_INCOMPLETE'),
                (0,LOG+LOG,'FOREGROUND_IDLE_TRACE_INCOMPLETE'),
                (0,b'wineserver: shutting down\nwineserver: starting (pid=17)\nwineserver: exiting (pid=17)\n','FOREGROUND_IDLE_TRACE_INCOMPLETE')):
            self.assertEqual(oracle.verdict('foreground_idle45',OWNER,rows,0,17,rc,log),want)
        for args in (('ordinary',OWNER,rows,1),('ordinary',OWNER,rows,0,17,0,LOG),
                ('foreground_idle45',OWNER,rows,0,18,0,LOG)):
            with self.assertRaises(ValueError):oracle.verdict(*args)
if __name__=='__main__':unittest.main(verbosity=2)
