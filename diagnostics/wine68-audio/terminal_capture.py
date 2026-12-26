"""Actual terminal trace, close/hold contrast plus explicit native drain."""
from capture import main
TRIALS=((0,"variable-close","trivial"),(32,"close","trivial"),(32,"hold","trivial"),
        (64,"close","trivial"),(64,"hold","trivial"))
if __name__=="__main__":
    raise SystemExit(main(TRIALS,rewind="disabled",terminal=True))
