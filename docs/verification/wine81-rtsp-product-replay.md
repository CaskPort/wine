# Exact archived #81 RTSP live-source product replay

Diagnostic-only branch, no merge/release and no new Wine build. Base is
PR #81 head 4714b312b215da4d62821ac94c5b06846581b9f9 (tree
9573a24bf211f8a76d7792c3ed281671f347eb92), stacked on #68
a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b. Synthetic merge
074a97131e1e101a806fba486cc2ae5fc57922ea has exact same tree; original
codeload archive SHA-256
8104e946a7f3e0e708c3ac0f884ed39f5ea74af189009202be6982d899f7fe3b.
Patch-tree a46bb4187d83ca24c8ecc119c31c3ab651435183 and series SHA-256
4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3 match
the earlier actual diagnostic producer. Standard producer run 51966667464,
job 160671902214, workflow 400219039. Producer job and workflow independently observed completed successfully.
Candidate artifact 17922141544 (521,231,112 byte ZIP SHA-256
89ef9669853ed45e794ba4315f53c27858711260d5579a037b77e26389bcf3a7),
boot artifact 17921708099 (862 byte ZIP SHA-256
e982de165770ed118caf691e69e92e590ed3d4e0b7e725a15c1bda5a57e01e68).
Downloaded actual boot ZIP independently verified both fresh PE32/PE64
markers and its exact tested inner checksum
aac630e20e8216826d8428ed0ca9504dec5747ff990e8f70d12685d918141278.
The replay verifies the candidate outer ZIP against these measured
metadata and derives actual inner size from the verified ZIP member, not
an inferred or fabricated size. Product RTSP probe still not run.

The original diagnostic run 51627833790 actually ran PE64 finite MP4 and
live RTSP startup (four advancing frames each), followed by actual TCP
loopback RTP stall/recovery with leaky and no-resume negative controls.
Evidence artifact 17788861430 SHA-256
2bb66cd45a86b21a4ecd4343b6e11c98b07b19a04ef48dbbe18c45b4516d5376
was independently downloaded and checked: hold 5511ms, unchanged RTP
116/116 then resumed to132, four real decoded frames. Original finite
WAITING=1, live WAITING=0. Exact nine original observer blobs from
24b97b6ac9629e4f218c98b06f08391c88792eb4 are checked before execution,
unchanged and isolated per case using the original loopback-only network
and PID namespaces, no credentials and nonroot runtime. Exact original
startup 255s/stall 200s outer limits, inner controls unmodified.

This replay independently validates exact PR run/head, merge parents/tree,
same-run candidate+PE32/64 boot receipt, outer ZIP and inner manifest/hash.
It uses exact built generated mfmediaengine.h with previous confirmed SHA,
and actual installed winedmo library FFmpeg ABI 60, not host Wine. The
new wrapper additionally requires direct child return code, bounded
output, no surviving owned process group, root-side process scan limited
to the private disposable root, and confirmed private-root removal.
Namespace init exit gives kernel teardown for detached descendants.
Unknown cleanup is incomplete, not green. Raw private/guest logs/prefixes
are not uploaded; sanitized fixed markers, lane statuses, exact hashes,
package versions and cleanup are retained.

This is **PE64 RTSP** runtime, not PE32 RTSP, physical/remote stream,
VRChat/AVPro, other protocols or assembled Proton. The original runtime's
PE32 and PE64 startup receipt is a separate boot witness. The historical
broad archived run 51636984839 had the PE32 MPEG2/MPG and WMV2/ASF
timeouts preserved red; targeted run 51638978473 passed four separate
DirectShow fresh/warm cases on that earlier same RTSP-stacked archive.
That is independent DirectShow evidence, not four RTSP cases or a full
media pass, and is not rerun by this focused product replay.

Local seal and lifecycle-policy controls are synthetic only. Historical
projection parsed with stricter checks; no #81 product runtime generated
yet, no new build, no push or release at preparation.
