# Qwen4 on Mac: two concurrent agents

A standalone Apple Silicon recipe for [Qwen4-35B-A3B EXL3 2.65bpw MLX V2](https://huggingface.co/raulwesche/Qwen4-35B-A3B-EXL3-2.65bpw-MLX-V2). Two clients, six rounds each, 12 simulated file requests and 12 JSON answers. Time measures both clients finishing, not tokens per second.

**Development preview.** This repository carries the 7.9 patch, launcher, test client and [measurements](measurements.json). It applies the patch to a private local checkout of [mlx-exl3 at 0746e01](https://github.com/Weschera/mlx-exl3/tree/0746e01a44c9374214ecafbcb3b42bc2f5313053). It does not alter an existing runtime installation. The unpatched checkout loads V2 but does not provide this agent profile. The model card's older setup is not needed.

## Run it

Use a recent Apple Silicon Mac with Git, Metal and [uv](https://docs.astral.sh/uv/getting-started/installation/). The default download is about 26 GB. Leave extra space for the environment and caches. Tested on M4 Max 128 GB and M4 24 GB; 16 GB and M5 were not tested.

```bash
git clone https://github.com/Weschera/qwen4-mac-agents.git
cd qwen4-mac-agents
./prepare.sh
./serve.sh
```

`prepare.sh` creates `.runtime` and `.venv`, checks the patched sources against `source.sha256`, and installs the agent dependencies. `serve.sh` downloads the [pinned bundle](https://huggingface.co/raulwesche/Qwen4-35B-A3B-EXL3-2.65bpw-MLX-V2/tree/82ff8515717b735c091c446ec67813302528966a) on first use. To reuse an existing copy, set `MODEL` to the absolute bundle root containing `mlx-exl3-v2.json`, **not** its `exl3/` directory. For the Studio settings, run `PROFILE=studio ./serve.sh` instead. The default `mini` profile leaves both experimental long-prefill flags off. Neither profile enables rolling decode.

In another terminal in the recipe directory, once the server is ready:

```bash
curl -fsS http://127.0.0.1:8097/v1/models
.venv/bin/python bench.py
```

Look for `counts: [12, 12]` and `expected: 24` in the final JSON. `results/` contains the requests, replies, timings and grades. No files requested by the model are opened and no generated code runs. Stop the server with Ctrl+C. It listens only on loopback; keep it local. Each launch gets its own `.cache/kv.*` directory. These directories persist and may contain sensitive state. Remove obsolete ones only after shutdown.

For your own Chat Completions client use model `exl3v2`, `temperature: 0`, `chat_template_kwargs: {"enable_thinking": false}`, `mtp_profile: "agent79"` and a nonempty `prompt_cache_key` unique to each trusted session. Send the growing history with each request. The optimized structured path targets prompts up to 8,192 tokens. See [bench.py](bench.py) for tool and JSON schema requests.

## Results

Mac Studio, M4 Max, 128 GB. Two runs per setup. The last column is the mean of the two **whole-suite** sampled server process footprint peaks, not model size or agent-only memory.

| Setup | Agent wall time | Correct per run | Mean peak GiB |
| --- | ---: | ---: | ---: |
| oMLX 0.8.5 | 7.80 s | 24/24 | 36.98 |
| MLX-Serve 26.12.2 | 9.27 s | 24/24 | 37.16 |
| mlx-exl3 + this 7.9 patch | 9.77 s | 24/24 | 18.39 |

**Different setups, not an engine-only comparison.** The EXL3 bundle uses 2.5-bit routed experts, direct Q6 dense projections and a disk-backed, memory-mapped Engram lookup table. 2.65 bpw describes the projection payload, not the entire file. The other servers used the same [MLX Community oQ4e-mtp revision](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ4e-mtp/tree/1818a053e7a73515b84be7661dd628c4db7e375f) with a resident table. Quantization, memory residency, templates and software differ. The current oQ4e-mtp main branch has different shards. oMLX was fastest on the agent test. Both competitors were faster on cold long-context prefill too.

**Mac mini, M4, 24 GB:** one separate EXL3 run, 33.42 s, 24/24. Memory pressure deferred work 20 times; concurrent clients do not imply parallel GPU execution. No rival runs on the mini. A fresh install check of the standalone recipe on the Studio, using local V2 weights and the agent-only command, took 10.28 s and passed 24/24. That check is separate from the table.

### Why the same EXL3 weights got faster

| Development build | Seconds | Reused input tokens | Input tokens processed |
| --- | ---: | ---: | ---: |
| 7.7 | 30.51 | 4,096 | 7,268 |
| 7.8E | 11.19 | 7,680 | 3,684 |
| 7.9 | 9.77 | 8,257 | 3,107 |

Each build received 11,364 input tokens in the agent phase. Earlier checkpoints were 512 tokens apart, then 128. The new path also saves the exact prompt boundary per session and resumes from the longest matching prefix. It reuses model state, not answers. For structured output, validated history and grammar rules can propose a token; Qwen4 checks each proposal. These are cumulative changes, not a measurement of caching alone. The separate memory comparison above does not measure the effect of caching.

### Replaying the full workload

Start a fresh server for each run. Run `.venv/bin/python bench.py --full` **instead of** the agent-only command. Other compatible servers: add `--generic --url http://127.0.0.1:PORT/v1 --model MODEL_ID`, replacing both placeholders. The client does not install competing servers or measure their process memory.

- One server at a time, EXL3 / oMLX / MLX-Serve, then reverse order. Fresh private caches, no OS cache purge. One warmup excluded, 40 measured requests per run. Temperature 0, seed 623, top-p 1, thinking off except the two `on_` probes. No client token cap. The full suite includes repeated prompts, code, arithmetic, copying and retrieval at up to 18,856 input tokens on EXL3. The peak was sampled externally using macOS process physical footprint.
- oMLX: two concurrent requests, balanced memory guard, 1 GB hot and 1 GB paged SSD cache, MTP fixed depth 2. MLX-Serve: 131072 context, MTP min/max depth 2, `--ple-gpu --pld --prefix-cache-mem 1GB`. EXL3: `PROFILE=studio`, two slots, queue six, MTP depth 2, automatic prefill, 1 GiB RAM and 1 GiB disk prefix budgets.
- **24/24 is only the agent score.** Each client requests an exact path, receives a simulated Python function, then returns its result as JSON. All setups missed the two thinking-off reasoning probes; the other two also missed the strict records check. The full client exits nonzero on strict mismatches and retains results. Two trials are descriptive, not a general quality or speed ranking.

Credits: [Qwen](https://huggingface.co/Qwen/Qwen4-35B-A3B) for the base model, [MLX Community](https://huggingface.co/mlx-community) for the comparison quant, [Raul Wesche](https://huggingface.co/raulwesche) for the V2 pack, and the mlx-exl3 contributors. The [MIT notice](LICENSE) covers the runtime source material, including the frozen retrieval fixture. Weights are distributed separately under their model licenses.
