"""Same sealed Wine fixture with one actual no-rewind null sink per lane."""
from capture import main

# Fixed-rate same-run cold positive: measured exact in prior A/B.
# Native variable direct drain controls compare the same actual methods to
# both ABIs. All only change the prior sink to norewinds=true.
TRIALS=((0,"fixed-close","trivial"),)+tuple(
    (bits,mode,method)
    for method in ("trivial","auto")
    for bits,mode in ((0,"variable-close"),(0,"variable-prime"),
                      (32,"close"),(32,"hold"),(32,"prime"),
                      (64,"close"),(64,"hold"),(64,"prime")))

if __name__=="__main__":
    raise SystemExit(main(TRIALS,rewind="disabled"))
