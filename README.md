# Vera · magicpin challenge

Vera turns business events into WhatsApp drafts. It returns JSON to the judge and never publishes a post, places an order or books a slot.

## Run on Windows

In this folder, run `python -m pip install -r requirements.txt` and then `python bot.py` with Python 3.11+. Visit http://127.0.0.1:8080/v1/healthz. Counts start at zero until the judge pushes contexts.

**Optional model mode** uses a key in a local file named `.env` beside bot.py, containing `GROQ_API_KEY=your_key` or `OPENAI_API_KEY=your_key`. Restart after changing it. The Desktop is synced by OneDrive. To avoid syncing a secret, set GROQ_API_KEY or OPENAI_API_KEY in your environment and set `$env:VERA_MODEL="1"` in PowerShell instead. Never commit or upload a key. API use may incur charges. Set `$env:VERA_OFFLINE="1"` to force local operation.

## How it decides

`bot.compose(category, merchant, trigger, customer=None)` selects event facts and a next step using category benchmarks, merchant performance, active offers and recent intent. Customer reminders use consent, visit details and language preferences. Some generated events contain placeholders, so richer event details and verified booking availability would help.

For eligible merchant drafts, GPT-OSS 120B on Groq or GPT-4.1 mini on OpenAI chooses supporting evidence and phrasing from verified fragments in one batch per tick. It receives merchant draft text, category tone and engagement labels. It cannot supply arbitrary claims. Choices are validated and cached in memory. Customer composition and replies stay local. The model returns a named choice for each draft under a strict JSON schema. Only missing or invalid choices are retried within a ten-second tick budget. The original draft remains available on failure. Tick response headers X-Vera-Model, X-Vera-Fallback and X-Vera-Local distinguish these paths. Temperature zero reduces variation across restarts but cannot guarantee identical model decisions. The included 30 offline drafts are reproducible. Review-only drafts without appropriate consent are never sent by the live bot.

| Route | Behavior |
| --- | --- |
| GET /v1/healthz | Uptime and counts for all four context types |
| GET /v1/metadata | Team, version and configured model |
| POST /v1/context | Atomic replacements, idempotent retries, 409 for older versions and 400 for malformed requests |
| POST /v1/tick | Up to 20 prioritized, deduplicated actions using the simulated clock. Checks expiry, ownership, consent and context changes. Template format is `{{1}}, {{2}}`. |
| POST /v1/reply | Send, wait or end based on the participant, conversation, current request and opt-out status |
| POST /v1/teardown | Clear test memory and model cache |

## Testing and scoring

For a GitHub checkout run `$spec = (Get-Location).Path`. For the Desktop copy set `$spec` to the extracted challenge folder containing judge_simulator.py. From the bot folder run

```powershell
python -X utf8 "$spec/dataset/generate_dataset.py" --seed-dir "$spec/dataset" --out "$spec/expanded"
python -X utf8 submission.py "$spec/expanded"
python -X utf8 verify.py "$spec"
```

Verification uses the challenge date, offline simulator scenarios and mocked model failures. Its numeric fallback cannot assess message quality. For a paid local dry run with a valid key, use `python -X utf8 evaluate.py "$spec"`. This sends synthetic test contexts including customer fields to the selected provider using the supplied simulator’s judging prompt, scores all 30 pairs and writes evaluation.json with the five dimension averages and per-message feedback. Evaluation stops if any model request still needs a fallback after retries. Each result records its composition path. To rescore a saved report without regenerating drafts, pass its path as a second argument to evaluate.py. That writes baseline.json. Groq uses the same model for composition and scoring, which can bias results. Official judging includes unseen updates.

## Hosting

Use one persistent Linux worker with the Procfile. Restarting clears state. Restrict access to the judge, especially teardown. CONTACT_EMAIL overrides the public team email. Set SUBMITTED_AT for a fixed UTC submission timestamp. The host sets PORT. On Render, a configured GROQ_API_KEY enables model mode unless VERA_OFFLINE is 1. Configure API secrets on the host if using model mode. Submit the hosted URL separately.
