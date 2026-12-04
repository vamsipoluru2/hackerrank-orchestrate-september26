# Free-tier purchase planner comparison

**December 5, 2026.** Qwen 3.8 27B on Groq was the best live option in this run. Three Groq models matched all 36 expected choices, and Qwen had the lowest median and p95 response latency of the three. The offline policy also matched all 36 expected choices and remains the application default.

| Model | Execution | Raw matches | Fallbacks | Final matches | Median / p95 response | Input / output tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Offline policy | Local code | — | 0 | 36/36 | — | 0 / 0 |
| **Qwen 3.8 27B** | Groq Free | **36/36** | **0** | **36/36** | **183 / 232 ms** | 4,536 / 228 |
| GPT-OSS 20B | Groq Free | 36/36 | 0 | 36/36 | 495 / 640 ms | 6,495 / 2,249 |
| GPT-OSS 120B | Groq Free | 36/36 | 0 | 36/36 | 519 / 753 ms | 6,495 / 2,546 |
| Gemini 3.5 Flash-Lite | Google Gemini Free | 33/36 | 3 | 36/36 | 1,117 / 4,354 ms | 3,996 / 207 |
| Qwen2.5 0.5B Instruct Q4_K_M | Local llama.cpp | 21/36 | 15 | 36/36 | 2,364 / 4,993 ms | 4,320 / 234 |
| SmolLM2 360M Instruct Q8_0 | Local llama.cpp | 20/36 | 16 | 36/36 | 1,329 / 3,019 ms | 4,926 / 252 |

Compared with local Qwen2.5 0.5B, Groq-hosted Qwen 3.8 27B raised raw goal alignment from **58.3% to 100%** (**+41.7 percentage points**), reduced median response time by **92.2%**, and took fallbacks from **15 to 0**. These are comparisons between model and hosting configurations on one machine and network. Local Qwen had nine goal mismatches and six ineligible choices. Gemini had three responses that failed the strict JSON schema check. All 216 live calls completed at the provider level.

## Method and scope

- Used the existing 36 labeled synthetic timing cases. They cover 12 scenario shapes across three deadlines, with 18 earliest, 15 flexibility, and three deferral cases. The suite includes boundary cases that the production adapter can resolve without calling a model.
- Sent the production prompt, a purchase preference, and synthetic candidate IDs and dates. Expected labels were withheld from the model request. Models received the same prompt and a temperature of zero. llama.cpp used a 96-token cap with prompt caching disabled, and cloud adapters used a 256-token cap. GPT-OSS ran with low reasoning effort, Groq Qwen with reasoning disabled, and Gemini with minimal thinking. No tools or grounding were requested.
- Counted a raw reply as correct only when it parsed as a single choice, picked an eligible option, and matched the reference. When it failed, the benchmark applied the same offline policy used by the website. Final scores therefore measure the guarded system. The models select timing options and the financial engine computes amounts, dates and reserve checks.
- Timed serial requests per model, from the client call through response validation, excluding deliberate pacing. P95 uses inclusive interpolation. Local inference used four threads on an Intel Core i5-10300H with llama.cpp build 12751. Cloud times include network round trips. Token totals are provider-reported and may count hidden reasoning differently.
- Used the account owner's confirmed Groq and Gemini free tiers and existing local GGUF files. GPT-OSS ran on Groq. OpenAI's API and Hugging Face hosted inference were outside this run. Gemini is included as a free-tier hosted comparator. [Groq rate limits](https://console.groq.com/docs/rate-limits) · [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) · [Qwen model card](https://console.groq.com/docs/model/qwen/qwen3.8-27b)

This suite measures purchase-goal alignment on fixed timing options. A separate regression matched all 355 existing public, development and bulk predictions, explanations and validation results. The known D02 expected failure remains. The best live result is a portfolio benchmark finding. The Docker website retains its existing planner configuration.

[Per-case results, model hashes and source fingerprints](../code/evaluation/planner_comparison/2026-12-05.json) · [Free-tier setup](BENCHMARKS.md#compare-planner-models)

## Reproduce the model comparison

Run from the repository root. For local tests, run Qwen with the alias `qwen` on port 8081 and SmolLM2 with the alias `smollm2-360m` on port 8098. Use the GGUF files identified by the hashes in the results. For cloud tests, use accounts confirmed to be on the provider's free plans. Run the commands in separate terminals to overlap provider pacing.

```powershell
python code/evaluation/tools/compare_planners.py --free-tier `
  --llama qwen=http://127.0.0.1:8081 --llama smollm2-360m=http://127.0.0.1:8098 `
  --output .local/local-planners.json
python code/evaluation/tools/compare_planners.py --free-tier `
  --groq openai/gpt-oss-20b --groq openai/gpt-oss-120b --groq qwen/qwen3.8-27b `
  --output .local/groq-planners.json
python code/evaluation/tools/compare_planners.py --free-tier `
  --gemini gemini-3.5-flash-lite --output .local/gemini-planners.json
```

## Résumé bullet

> Improved raw purchase-planner goal alignment from 58.3% to 100% and reduced median response latency by 92.2% across 36 synthetic cases by benchmarking six no-cost model configurations and identifying Groq-hosted Qwen 3.8 27B as the best-performing live option.
