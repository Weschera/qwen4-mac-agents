#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
unset PYTHONPATH
export TOKENIZERS_PARALLELISM=false EXL3_ROLL79=0
case "${PROFILE:-mini}" in
  studio) export EXL3_BANK79=1 EXL3_LONG79=1 ;;
  mini) export EXL3_BANK79=0 EXL3_LONG79=0 ;;
  *) echo 'PROFILE must be studio or mini' >&2; exit 1 ;;
esac
if [[ -z "${MODEL:-}" ]]; then
  MODEL=$(.venv/bin/python -c 'from huggingface_hub import snapshot_download; print(snapshot_download("raulwesche/Qwen4-35B-A3B-EXL3-2.65bpw-MLX-V2", revision="82ff8515717b735c091c446ec67813302528966a"))')
fi
[[ -f "$MODEL/mlx-exl3-v2.json" ]] || { echo 'MODEL must point at the V2 bundle root' >&2; exit 1; }
mkdir -p .cache
prefix=$(mktemp -d "$PWD/.cache/kv.XXXXXXXX")
exec .venv/bin/python -Bu -m mlx_exl3.cli serve "$MODEL" \
  --host 127.0.0.1 --port "${PORT:-8097}" --model-id exl3v2 \
  --speculative mtp --draft-tokens 2 --scheduler-slots 2 --scheduler-queue 6 \
  --agent-mode --no-warmup --auto-prefill --prefix-ram-mib 1024 \
  --prefix-ssd-mib 1024 --prefix-dir "$prefix"
