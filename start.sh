#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
cd "$DIR"

echo "=========================================================="
echo " 🧊 Starting Kryonix Fact-Verification & Research Engine"
echo "=========================================================="

if [ ! -d ".venv" ]; then
    echo "❌ Error: Virtual environment .venv not found!"
    exit 1
fi

echo "🚀 Starting server at: http://localhost:8000"
echo "👉 Press Ctrl+C anytime to stop."
echo "=========================================================="

export PYTHONPATH="$DIR/src:$PYTHONPATH"
exec "$DIR/.venv/bin/uvicorn" kryonix.api.app:app --host 0.0.0.0 --port 8000
