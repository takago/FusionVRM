#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
VOX_DEVICE=auto
NO_VAD=0
for arg in "$@"; do
    case "$arg" in
        --cpu) VOX_DEVICE=cpu ;;
        --cuda) VOX_DEVICE=cuda ;;
        --no-vad) NO_VAD=1 ;;
        *) echo "不明なオプション: $arg" >&2; exit 2 ;;
    esac
done
for cmd in python3 node npm parec pactl; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo "必要なコマンドがありません: $cmd" >&2
        echo 'Python 3.12，Node.js 22，pulseaudio-utils の導入を確認してください．' >&2
        exit 1
    fi
done
if command -v dpkg-query >/dev/null 2>&1; then
    if ! dpkg-query -W -f='${Status}\n' libxcb-cursor0 2>/dev/null | grep -q '^install ok installed$'; then
        echo 'QtのX11依存ライブラリがありません．sudo apt-get install libxcb-cursor0 を実行してください．' >&2
        exit 1
    fi
fi
for cmd in ffmpeg ffprobe; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo '動画生成・変換を利用する場合は sudo apt install ffmpeg を実行してください．' >&2
        break
    fi
done
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
if ! .venv/bin/voxlock download; then
    echo "VoxLockモデルの取得に失敗しました．後で .venv/bin/voxlock download を実行してください．" >&2
fi
.venv/bin/python main.py --setup-voxlock "$VOX_DEVICE"
npm install --include=optional
npm run build
if [[ "$NO_VAD" == 0 ]]; then .venv/bin/python setup_vad.py; fi
printf '\nセットアップ完了．以下で起動してください．\nsource .venv/bin/activate\npython main.py\n'
