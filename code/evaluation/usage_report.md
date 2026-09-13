# Usage report — model providers, calls, tokens, and cost

This report covers the final full-dataset run that produced the submitted
`output.csv` (250 rows, `dataset/requests.csv`), run via:

```
python code/main.py
```

## Model providers and names

| purpose | provider | model | where |
|---|---|---|---|
| Message fact extraction (fallback only, see below) | Anthropic | `claude-haiku-4-5-20251001` | `code/llm_provider.py` (`call_text`), invoked from `code/message_extraction.py` |
| Image/receipt/payslip fact extraction | Anthropic | `claude-haiku-4-5-20251001` | `code/llm_provider.py` (`call_vision`), invoked from `code/vision_extraction.py` |

`decision_explanation` and every affordability/payment decision are produced
by deterministic Python (`code/simulate.py`, `code/plans.py`,
`code/explain.py`, `code/main.py`) — no model call is made to generate the
decision itself, only to extract structured facts from unstructured
messages and images ahead of the deterministic pipeline.

## Model calls for this run

**0 live API calls were made.** Verified directly:

- `dataset/messages.csv` contains 215 messages; `dataset/images.csv`
  contains 16 images. `code/cache/message_facts.json` and
  `code/cache/image_facts.json` (both committed to the repository) already
  hold an entry for all 215 message_ids and all 16 image_ids — a 100% cache
  hit rate, checked by direct set-difference against the dataset files as
  part of this run's own audit.
- `ANTHROPIC_API_KEY` was not set in the environment that produced this
  run's `output.csv`; `code/llm_provider.py:is_configured()` — the one
  gate every call site checks before making a network request — returned
  `False` throughout.
- Message extraction has a deterministic, rule-based extractor
  (`message_extraction._rule_based_extract`) that runs *before* any model
  call is attempted; the LLM is only a fallback for messages the rules
  cannot confidently classify. All 215 of this dataset's messages already
  have a cached result, so this fallback path was not exercised in this run
  either way.

Because 0 calls were made, this run's own input tokens, output tokens, and
cost are all **0**.

## Historical cache population (honesty note, not part of this run's cost)

The two cache files were populated by earlier calls made during development,
using the same provider/model listed above (`claude-haiku-4-5-20251001`, via
`code/llm_provider.py`). Those calls' per-call token counts and cost were
**not persisted to any durable log** — `code/llm_provider.py`'s `USAGE_LOG`
is an in-process list only, and nothing in this repository writes it to a
file. Per-call token/cost figures for that original cache population are
therefore **not reconstructable from repository evidence**, and are not
reported here rather than estimated or invented. What is directly verifiable
from the repository is the cache's current content and its complete (100%)
coverage of the dataset's messages and images, both re-confirmed for this
report.

## Totals for the run that produced `output.csv`

| metric | value |
|---|---|
| model calls | 0 |
| input tokens | 0 |
| output tokens | 0 |
| total tokens | 0 |
| average tokens per request (250 requests) | 0 |
| estimated total cost | $0.00 |
| estimated cost per request | $0.00 |

## Reproducing this measurement

```
cd code
python -c "
import message_extraction, vision_extraction, csv
msgs = {r['message_id'] for r in csv.DictReader(open('../dataset/messages.csv', encoding='utf-8'))}
imgs = {r['image_id'] for r in csv.DictReader(open('../dataset/images.csv', encoding='utf-8'))}
import json
mcache = json.load(open(message_extraction.CACHE_PATH, encoding='utf-8'))
icache = json.load(open(vision_extraction.CACHE_PATH, encoding='utf-8'))
print('messages missing from cache:', msgs - mcache.keys())
print('images missing from cache:', imgs - icache.keys())
import llm_provider
print('ANTHROPIC_API_KEY configured:', llm_provider.is_configured())
"
```

An empty result for both "missing from cache" lines, together with
`ANTHROPIC_API_KEY configured: False` (or no key present in the shell that
runs `code/main.py`), reproduces the zero-call result reported above. If a
future run is made with a different, less-complete cache or a configured API
key, `llm_provider.USAGE_LOG` will contain one `UsageRecord` per live call
made (model, purpose, input_tokens, output_tokens); this report should be
regenerated from that log for that run rather than reused.
