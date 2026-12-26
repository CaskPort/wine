# X11 native relative raw motion ownership

Preserve the existing Wine foreground/client raw route and cursor/legacy
motion while enabling a narrowly fenced desktop-owner relative sample for
explicit background raw mouse registrations on the active input desktop.

## Product overlay

Stage1 patches in valve-graphics-wsi are inseparable and ordered: 0003
prevents desktop duplicate relative motion from becoming legacy cursor
movement or extra WM_INPUT; 0004 preserves the original hardware send
flags across accumulation/flush and separates raw-only samples. The owner
patch is after both and supplies the narrowly admitted native relative
motion otherwise intentionally dropped by 0003.

The desktop connection must be the actual full desktop HWND's owning
Wine thread. It must confirm XI2 >= 2.1 (major 2), relative X/Y master
axes 0/1, its root subscription, hierarchy notification and private
connection proof. The server ties generation and epoch to the published
owner. Client root-subscription reservations precede native selection and
remain held until checked deselection or thread exit. A new epoch must
have a checked native fence; out-of-window serials and duplicate/out of
order generation-local sample counters are rejected. Ordinary Wine raw
client/core delivery remains available; unsupported native configurations
fall back without enabling duplicate cursor/raw paths.

An admitted relative sample is emitted only as RIM_INPUTSINK with the
existing raw mouse formatter for a live exact full HWND on the current
desktop owned by the process that explicitly registered RIDEV_INPUTSINK.
Default/EXINPUTSINK-only or foreign-window registrations are excluded.
Native delivery has no legacy cursor, button, hook or absolute replay;
the normal foreground path still routes RIM_INPUT and ordinary
background registrations normally. The owner request is not a security
boundary against an already trusted native driver or X server.

There is no environment or test activation flag. The owner route remains
conditional on the native capability and server checks above. The product
protocol omits the earlier diagnostic-only TEST operation (value 3 is
unrecognized), its unused query/arm request fields, and the unused
eligible-target counter in the delivery reply. The accepted status only
means the sample was admitted; per-target PE receipts are required to
establish runtime delivery. The normal Wine TRACE channel remains.

## Verification boundary

Product basis: #68 head `a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b`.
Earlier diagnostic build `e5a43e3cfb7f4b8308216af032c4976e1c1b5914`
passed full hosted build [51994014116](https://github.com/CaskPort/wine/actions/runs/51994014116).
The first runtime lane stopped before Wine motion on an uncertain
private prefix state. The same sealed artifact subsequently passed
[52001697622](https://github.com/CaskPort/wine/actions/runs/52001697622)
with both PE32/PE64 exact native (-19,+13) one RIM_INPUTSINK, no
default/receiver/legacy cursor replay, ordinary Wine A/B raw paths and
generation/fence/peer lease proof. The earlier runtime-red receipt
remains historical evidence of an incomplete diagnostic, not a product
failure. This is evidence for the diagnostic predecessor, not this
cleaned product build.

The product candidate requires its own full build and actual both-ABI
replay because removing the unused diagnostic operation/fields changes
the generated protocol. Re-run the exact signed relative Xorg test:
actual per-target PE receipts, one authenticated native owner delivery,
the same generation/epoch/serial/fence/sample and peer proofs, normal
Wine A/B, and no duplicate/default/receiver/cursor/legacy motion. Reject
old diagnostic wire schema. Retain independently exercised wrong-owner,
foreign scope, replay, and wrong-generation controls.

No claim for all X11/Xwayland hardware/grab/focus races, buttons,
absolute motion, touch, or Wayland runtime. Product build/runtime and
merge/release are distinct; the prior diagnostic evidence cannot
substitute for new product runtime.
