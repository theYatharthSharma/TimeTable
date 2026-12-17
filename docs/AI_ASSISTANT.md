# AI assistant: setup and model check

Teachers and principals type a request in plain English ("apply leave for 16 Dec for personal
reasons"). The assistant works out what was meant, shows a card, and does nothing until the user
clicks **Confirm**. Design: `docs/superpowers/specs/2026-12-11-ai-assistant-design.md`.

## Turning it on for a school
1. Run `python -m app.db.init_db` once (adds the `use_ai_assistant` feature to the catalog).
2. As admin, open **Manage Access** and grant **Use AI Assistant** to the school's principal.
3. The principal and every active teacher of that school now see the chat button. Revoking the
   grant (or deactivating the principal) removes it from the whole school immediately.

## Running a model locally (Ollama)
1. Install Ollama (a recent version, 0.5 or newer, so structured JSON output works) and start it.
2. Pull a candidate, e.g. `ollama pull llama3.1:8b` (a 7-9B model needs roughly 8 GB of free RAM or GPU memory).
3. In `backend/.env`:
   ```
   LLM_BASE_URL=http://localhost:11434/v1
   LLM_MODEL=llama3.1:8b
   ```
   Any other OpenAI-compatible server (vLLM, llama.cpp server, ...) works the same way. Keep the
   server on infrastructure you control: user messages are sent to it.

## Choosing the model: the golden-set check
`backend/tests/golden/assistant_phrases.jsonl` holds ~200 English phrases (leave, swap, notice, and
things the assistant should refuse) with the exact fields a correct model returns. Score a model:

```powershell
cd backend
python -m scripts.eval_assistant --model llama3.1:8b          # full run, a few minutes
python -m scripts.eval_assistant --model qwen2.5:7b --limit 40  # quick look
```

A model is accepted only if **every intent scores at least 90%** of its fields (exit code 0). A
field the model invents that the user never said counts as a mistake. If no candidate passes, do
not lower the bar: try a larger model or improve the prompt in `services/assistant/llm_client.py`.

| Model | apply_leave | request_swap | publish_notice | unsupported | Result |
|---|---|---|---|---|---|
| llama3.1:8b | _not run yet_ | | | | |
| qwen2.5:7b | _not run yet_ | | | | |
| gemma2:9b | _not run yet_ | | | | |

`LLM_MODEL` in `core/config.py` is a **placeholder** until a model passes. Record the winner above
and set it in your `.env`.

## Limits worth knowing
- Messages: 500 characters; 20 per minute and 200 per day per user (kept in memory, so per server
  process; use a shared store if you run several workers).
- A proposal expires after 10 minutes and can be confirmed once.
- Notices go to all active teachers of the school; swaps stay requests until the colleague accepts.
