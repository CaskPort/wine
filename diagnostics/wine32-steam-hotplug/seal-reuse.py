"""Reuse exact producer validation; the only change is the consumer branch identity."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'wine68-sdl-fallback'))
import seal
assert seal.CONSUMER=='refs/heads/dot/diag-wine68-sdl-fallback'
seal.CONSUMER='refs/heads/dot/diag-wine32-steam-hotplug'
seal.main()
