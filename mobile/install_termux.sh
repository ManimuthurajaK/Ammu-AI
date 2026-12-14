#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

pkg update -y
pkg install -y python termux-api curl
python -m pip install --upgrade pip

mkdir -p "$HOME/storage/shared/Ammu"
termux-setup-storage

printf '\nInstall a llama.cpp server package or build it for your phone:\n'
printf '  pkg install llama-cpp\n'
printf 'If that package is unavailable, use a Termux-compatible llama.cpp build.\n'
printf '\nStart the server on 127.0.0.1:8080, then run:\n'
printf '  python ammu_mobile.py\n'
