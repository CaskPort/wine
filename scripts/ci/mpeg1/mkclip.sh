#!/usr/bin/env bash
set -euo pipefail
ffmpeg -nostdin -y -v error -f lavfi -i 'color=c=red:size=160x120:rate=25:duration=1' \
  -f lavfi -i 'color=c=blue:size=160x120:rate=25:duration=1' \
  -f lavfi -i 'sine=frequency=997:sample_rate=44100:duration=2' \
  -filter_complex "[0:v][1:v]concat=n=2:v=1:a=0,drawbox=x=4:y=40:w=16:h=40:color=black:t=fill,drawbox=x=4:y=40:w=16:h=40:color=white:t=fill:enable='bitand(n,1)',drawbox=x=28:y=40:w=16:h=40:color=black:t=fill,drawbox=x=28:y=40:w=16:h=40:color=white:t=fill:enable='bitand(n,2)',drawbox=x=52:y=40:w=16:h=40:color=black:t=fill,drawbox=x=52:y=40:w=16:h=40:color=white:t=fill:enable='bitand(n,4)',drawbox=x=76:y=40:w=16:h=40:color=black:t=fill,drawbox=x=76:y=40:w=16:h=40:color=white:t=fill:enable='bitand(n,8)',drawbox=x=100:y=40:w=16:h=40:color=black:t=fill,drawbox=x=100:y=40:w=16:h=40:color=white:t=fill:enable='bitand(n,16)',drawbox=x=124:y=40:w=16:h=40:color=black:t=fill,drawbox=x=124:y=40:w=16:h=40:color=white:t=fill:enable='bitand(n,32)'[v]" -map '[v]' -map 2:a \
  -threads 1 -pix_fmt yuv420p -c:v mpeg1video -bf 0 -g 10 -q:v 2 -r 25 \
  -c:a mp2 -ac 1 -b:a 128k -ar 44100 -f mpeg fixture.mpg
ffprobe -v error -count_frames -show_streams -show_format -of json fixture.mpg | python3 verify.py --check-source
ffmpeg -v error -i fixture.mpg -map 0:v -pix_fmt rgb24 -fps_mode passthrough -f rawvideo - | python3 verify.py --check-ids
sha256sum fixture.mpg
