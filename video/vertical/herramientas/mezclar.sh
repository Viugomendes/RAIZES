#!/bin/sh
# Mezcla voz + música + efectos. Uso: mezclar.sh TRABAJO REAL_SFX
# TRABAJO contiene mudo.mp4 (render sin sonido), voz.wav y musica.wav.
# REAL_SFX es la carpeta skills/real-sfx de github.com/Clipwing/skills, con
# sonido/efectos dado de alta como biblioteca en su config.json.
set -e
aqui=$(cd "$(dirname "$0")/.." && pwd); t=$(cd "$1" && pwd); cd "$2"
ffmpeg -v error -y -i "$t/voz.wav" -i "$t/musica.wav" -filter_complex "[0:a]highpass=f=80,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120:makeup=2,loudnorm=I=-15.5:TP=-2:LRA=9,aresample=48000,pan=stereo|c0=c0|c1=c0,apad=whole_dur=36.8,asplit[v][k];[1:a]loudnorm=I=-21:TP=-3:LRA=14,aresample=48000[m0];[m0][k]sidechaincompress=threshold=0.03:ratio=3:attack=60:release=450[m];[v][m]amix=inputs=2:normalize=0,atrim=0:36.8,volume=-1.5dB,alimiter=limit=0.72:level=disabled:attack=3:release=60[o]" -map "[o]" "$t/base.wav"
ffmpeg -v error -y -i "$t/mudo.mp4" -i "$t/base.wav" -c:v copy -c:a aac -b:a 256k -shortest "$t/con-base.mp4"
python3 scripts/build_index.py
python3 scripts/from_cues.py "$aqui/sonido/eventos.json" --video "$t/con-base.mp4" --out "$t/cues.json" --ui library
python3 scripts/mix.py "$t/cues.json" --out "$t/final.mp4" --voice-safe --voice-depth light --target-lufs -14 --ceiling-db -1.5
