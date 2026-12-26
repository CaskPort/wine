# Native Wayland tracking ownership and event-order discriminator

This branch is diagnostic only. It uses the previous exact sealed Wine
frame-split build (run 51640846991, artifact 17796040551), not the still
unverified newer moveresize candidate. Build once is not repeated.
Real Sway 1.11 virtual pointer input and an inert native keyboard supply host
focus; the Win32 observer calls TrackMouseEvent only as the application would.
No Win32 input is injected and no user operation is required.

The fixture creates a parent and same-thread and cross-thread child HWNDs.
It requires actual WindowFromPoint, target thread and foreground witnesses.
It records application TME_QUERY, exact native exit/reentry protocol,
notifications, and blocks the owning UI thread for a fixed duration in
the delayed-pump cases. Cases distinguish registration before leaving,
registration after real native leave, rapid exit/reentry, nonclient leave,
hover cancellation, repeated leave and no unsolicited notifications.
Capture is observed separately, not used to assert an unverified Windows
capture-specific tracking contract.

Microsoft TRACKMOUSEEVENT documentation says TME_LEAVE registered while the
pointer is outside triggers immediate leave and no ongoing tracking; hover
outside is ignored; TME_NONCLIENT has its own notification types.
https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-trackmouseevent
https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-trackmouseevent

Wine's win32u per-thread tracking uses get_mouse_tracking_info and
check_mouse_leave. Current host pointer leave clears Wayland focus but the
Windows virtual cursor remains stale. A plain posted notification would
overtake earlier input that arms tracking. Even driver-private hardware
messages are checked before normal input in server/queue.c get_message.
Toplevel-only notification also cannot update a cross-thread child's
tracking state. This fixture seeks concrete discriminators before any fix.
A failure here preserves exact evidence; EVIDENCE_ERROR denotes unproved
setup rather than a product failure. No new Wine source or patch, no merge
or release, no cross-process child or physical hardware claim.
