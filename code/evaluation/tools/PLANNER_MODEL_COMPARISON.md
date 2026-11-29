# Purchase planner model comparison

The benchmark evaluates which preverified option a planner chooses for a single
full-payment purchase. The options are the earliest verified date, the desired
completion date, and deferring. The Python forecast calculates affordability.
The website validates the selected option before displaying the recommendation.

The 36 synthetic cases cover 12 option and preference combinations on three
dates. The expected choices are balanced across earliest, deadline, and defer.
The cases include available and unavailable dates, deadline misses, tied dates,
and explicit deferral. Exact choice accuracy uses all 36 cases as the
denominator. A valid choice can still disagree with the expected preference.
A blocked choice is an option the app would decline to display because it was
missing or missed the deadline.

## Measured results

| Planner | Exact choice accuracy | Valid replies | Malformed replies | Blocked choices | p50 | p95 | Input / output tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| Offline rules | 36/36 (100%) | 36 | 0 | 0 | <0.01 ms | 0.01 ms | 0 / 0 |
| Qwen2.5-0.5B-Instruct Q4_K_M | 12/36 (33.3%) | 36 | 0 | 0 | 1.63 s | 2.70 s | 5,991 / 216 |
| SmolLM2-360M-Instruct Q8_0 | 0/36 (0%) | 0 | 36 | 0 | 2.46 s | 3.80 s | 6,564 / 1,973 |

Each model received the same prompt and options with temperature zero and a
96-token output limit. The requests ran sequentially with prompt caching disabled.
Latency measures request completion after server startup. Both local models
incurred $0 in API fees. There were zero provider errors in the measured run.
Claude Haiku 4.5 was configured as a cloud option and awaits a measured run.

Qwen returned a valid deferral on every case, including 24 cases with a preferred
payment date. All 36 SmolLM2 requests succeeded over HTTP, but none met the
required response format. The offline rules implement the same preference rules
that define the benchmark. This result supports keeping the rules for this
specific planning step and using a separate evaluation for richer instructions.

The labeled CSV benchmark scores the full financial decision across six fields.
Its 4/25 exact-match result came from an offline run with zero model calls.
Changing the planner model leaves the calculation of the safe-to-pay amount and
the CSV benchmark untouched.

## Reproduce

The [benchmarks script](compare_planners.py) uses the same response validation
as the app. It sends only synthetic preferences and option dates.
Run the offline baseline from the repository root.

```powershell
python code/evaluation/tools/compare_planners.py
```

Download the Q4_K_M GGUF from [Qwen](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/blob/6dd44a1/qwen2.5-0.5b-instruct-q4_k_m.gguf) and the Q8_0 GGUF from
[Hugging Face](https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct-GGUF/blob/593b5a2/smollm2-360m-instruct-q8_0.gguf).
The measured run used [llama.cpp b12751](https://github.com/ggml-org/llama.cpp/releases/tag/b12751),
Windows x64 CPU, four threads, a 1,024-token context, one slot, and no GPU offload.
Start each server in its own terminal with `llama-server` on the PATH.

```powershell
llama-server -m qwen2.5-0.5b-instruct-q4_k_m.gguf --alias qwen2.5-0.5b-instruct-q4_k_m --host 127.0.0.1 --port 18081 --ctx-size 1024 --parallel 1 --threads 4 --n-gpu-layers 0
```

```powershell
llama-server -m smollm2-360m-instruct-q8_0.gguf --alias smollm2-360m-instruct-q8_0 --host 127.0.0.1 --port 18082 --ctx-size 1024 --parallel 1 --threads 4 --n-gpu-layers 0
```

```powershell
python code/evaluation/tools/compare_planners.py `
  --llama qwen2.5-0.5b-instruct-q4_k_m=http://127.0.0.1:18081 `
  --llama smollm2-360m-instruct-q8_0=http://127.0.0.1:18082 `
  --output planner-results.json
```

Use `--anthropic claude-haiku-4-5-20251001` with an
`ANTHROPIC_API_KEY` in the environment to add Claude. The script sends one
billable request per scenario and records provider-reported tokens.
