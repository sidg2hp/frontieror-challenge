#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")"
model=${1:?Provide a local GGUF path followed by trial options}
shift
runner=run_practice.py
if [[ ${1:-} == --bundle ]]; then
    runner=run_unseen.py
fi

release=.local/toolchain/b13728
binary_dir="$PWD/$release/llama-b13728-bin-ubuntu-cuda-12.8-x64/llama-b13728"
cuda_dir="$PWD/$release/cudart-llama-b13728-bin-ubuntu-cuda-12.8-x64/cudart-llama-b13728-bin-ubuntu-cuda-12.8-x64"
key_file=.local/toolchain/server.key
think_tokens=${FRONTIEROR_THINK_TOKENS:-0}
reasoning=off
if (( think_tokens > 0 )); then
    reasoning=on
fi
export LD_LIBRARY_PATH="$cuda_dir:$binary_dir"

test -r "$model"
test -x .venv/bin/python
mkdir -p .local/runs
python3 - "$key_file" <<'PY'
import os
from pathlib import Path
import secrets
import sys

key_path = Path(sys.argv[1])
try:
    descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    pass
else:
    with os.fdopen(descriptor, 'w') as key_file:
        key_file.write(secrets.token_urlsafe(32) + '\n')
PY

log=".local/runs/$(date +%Y%m%d-%H%M%S)-server.log"
"$binary_dir/llama-server" -m "$model" --host 127.0.0.1 --port 8077 \
    --api-key-file "$key_file" --no-webui --reasoning "$reasoning" \
    --reasoning-budget "$think_tokens" --parallel 1 \
    --ctx-size 6144 --gpu-layers all --threads 4 > "$log" 2>&1 &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true' EXIT

for _ in {1..30}; do
    if ! kill -0 "$server_pid" 2>/dev/null; then
        tail -n 20 "$log" >&2
        exit 1
    fi
    if curl -fsS --max-time 2 http://127.0.0.1:8077/health >/dev/null 2>&1; then
        FRONTIEROR_MODEL_NAME=$(basename -- "$model") .venv/bin/python "$runner" "$@"
        exit
    fi
    sleep 1
done

printf 'The model server did not become ready. See %s\n' "$log" >&2
exit 1
