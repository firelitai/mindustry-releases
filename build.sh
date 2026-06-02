#!/usr/bin/env bash
# Render the BGM and encode the confirmation MP3.
# Requires: pip install numpy scipy imageio-ffmpeg
set -euo pipefail

python3 build_bgm.py

FFMPEG="$(python3 -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())')"
"$FFMPEG" -y -loglevel error -i bgm_final.wav -codec:a libmp3lame -b:a 256k bgm_final.mp3

echo "Done: bgm_final.wav + bgm_final.mp3"
