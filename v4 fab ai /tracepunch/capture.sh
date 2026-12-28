#!/bin/bash
# Usage: ./capture.sh <class> [count=100] [interval_seconds=2]
# Takes <count> photos, one every <interval> seconds, into data/<class>/.
set -e
cls="$1"; count="${2:-100}"; interval="${3:-2}"
if [ -z "$cls" ]; then
  echo "Usage: $0 <class> [count] [interval_seconds]"
  echo "Classes: fertiliser_bag pesticide_container sprayer background"
  exit 1
fi

dir="$HOME/tracepunch/data/$cls"
mkdir -p "$dir"
stamp=$(date +%Y%m%d_%H%M%S)

preview="-n"
if [ -n "$DISPLAY" ] || [ -n "$WAYLAND_DISPLAY" ]; then preview=""; fi

if pgrep -x rpicam-hello >/dev/null || pgrep -x rpicam-vid >/dev/null; then
  echo "The camera is in use by another program (e.g. a preview window). Close it first."
  exit 1
fi

echo "Capturing $count photos of '$cls' every ${interval}s into $dir"
echo "Move the object between shots: angle, distance, background, lighting. Ctrl+C to stop."
rpicam-still $preview --width 1280 --height 960 \
  -t $((count * interval * 1000)) --timelapse $((interval * 1000)) \
  -o "$dir/${cls}_${stamp}_%04d.jpg" >/dev/null 2>&1 || true

echo "Done. $cls now has $(ls "$dir" | wc -l) photos."
