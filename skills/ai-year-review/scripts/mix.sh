#!/usr/bin/env bash
# Звук для ролика. Видео не перекодируется.
#   scripts/mix.sh work/video/out.mp4 final.mp4               — тихая дорожка (соцсети не любят файлы без звука)
#   scripts/mix.sh work/video/out.mp4 final.mp4 music.mp3     — музыка: обрезка по длине, плавные вход и выход, -16 LUFS
# Музыка — только с правом на такое использование (references/music.md).
set -euo pipefail
in="$1"; out="$2"; music="${3:-}"
dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$in")
if [ -z "$music" ]; then
  ffmpeg -y -v error -i "$in" -f lavfi -i anullsrc=r=48000:cl=stereo -shortest -map 0:v -map 1:a -c:v copy -c:a aac -b:a 64k -movflags +faststart "$out"
else
  fo=$(python3 -c "print(max(0, $dur - 2.5))")
  ffmpeg -y -v error -i "$in" -stream_loop -1 -i "$music" -filter_complex \
    "[1:a]atrim=0:$dur,asetpts=PTS-STARTPTS,afade=t=in:d=0.5,afade=t=out:st=$fo:d=2.5,loudnorm=I=-16:TP=-1.5[a]" \
    -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 160k -ar 48000 -movflags +faststart "$out"
fi
echo "$out ($dur с)"
