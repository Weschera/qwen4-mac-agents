#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
ref=0746e01a44c9374214ecafbcb3b42bc2f5313053
if [[ ! -e .runtime ]]; then
  git clone --no-checkout https://github.com/Weschera/mlx-exl3.git .runtime
  git -C .runtime checkout --detach "$ref"
  git -C .runtime apply --check ../agent79.patch
  git -C .runtime apply ../agent79.patch
fi
[[ "$(git -C .runtime rev-parse HEAD)" == "$ref" ]] || { echo 'Unexpected .runtime revision' >&2; exit 1; }
(cd .runtime && shasum -a 256 -c ../source.sha256)
uv venv --python 3.13 --allow-existing .venv
uv pip install --python .venv/bin/python -e './.runtime[agents,vision]' 'mlx==0.32.5' 'mlx-lm==0.32.2' 'transformers==5.27.0' 'huggingface-hub==2.6.0' 'jsonschema==4.26.0'
.venv/bin/python -m mlx_exl3.cli serve --help >/dev/null
