#!/bin/bash
# Even Reel 2 installer for macOS (Apple Silicon).
# Run from this folder:  bash install.sh
set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/EvenReel2"
SCRIPTS="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"
RIFE_URL="https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-macos.zip"

echo "Installing Even Reel 2..."

if ! /usr/bin/python3 --version >/dev/null 2>&1; then
  echo "Python 3 is missing. macOS will offer to install the command line developer tools; accept, then run this again."
  xcode-select --install || true
  exit 1
fi

mkdir -p "$DEST/rife"
cp "$HERE/er2.py" "$HERE/analyze.py" "$HERE/Even Reel 2.py" "$DEST/"

if [ ! -x "$DEST/venv/bin/python" ]; then
  echo "Creating the Python environment in $DEST/venv ..."
  /usr/bin/python3 -m venv "$DEST/venv"
fi
"$DEST/venv/bin/pip" install --quiet --upgrade pip
"$DEST/venv/bin/pip" install --quiet -r "$HERE/requirements.txt"

if [ -z "$(find "$DEST/rife" -name rife-ncnn-vulkan -type f 2>/dev/null)" ]; then
  echo "Downloading RIFE (about 440 MB) from github.com/nihui/rife-ncnn-vulkan ..."
  curl -L --fail -o "$DEST/rife/rife.zip" "$RIFE_URL"
  (cd "$DEST/rife" && unzip -q -o rife.zip && rm rife.zip)
fi
chmod +x "$(find "$DEST/rife" -name rife-ncnn-vulkan -type f | head -1)"

"$DEST/venv/bin/python" -c "import cv2, numpy, imageio_ffmpeg; print('Python packages OK')"

mkdir -p "$SCRIPTS"
cp "$HERE/Even Reel 2.py" "$SCRIPTS/Even Reel 2.py"

echo ""
echo "Done. Restart DaVinci Resolve, select clips in the Media Pool, then use Workspace > Scripts > Even Reel 2."
