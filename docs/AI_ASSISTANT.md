# AI assistant: setup and checks

Teachers and principals type a request in plain English ("apply leave for 16 Dec for personal
reasons"). The assistant works out what was meant, shows a card, and does nothing until the user
clicks **Confirm**. Design: `docs/superpowers/specs/2026-12-11-ai-assistant-design.md`.

## Quick start on Windows (about 15 minutes, most of it downloading)

1. **Install Ollama:** download it from https://ollama.com/download and run the installer. It starts
   in the background (a llama icon in the system tray). Use version 0.5 or newer.
2. **Download a model.** In PowerShell:
   ```powershell
   ollama pull qwen2.5:7b
   ```
   | Your PC | Model to start with |
   |---|---|
   | 16 GB RAM, or a graphics card with 8 GB+ | `qwen2.5:7b` (recommended) |
   | 8 GB RAM, no graphics card | `qwen2.5:3b` (faster, less accurate) |
   | plenty of memory | `llama3.1:8b` or `gemma2:9b` to compare |

   Without a graphics card a 7B model takes roughly 10-30 seconds per message. That is normal.
3. **Point the app at it.** In `backend/.env`:
   ```
   LLM_BASE_URL=http://localhost:11434/v1
   LLM_MODEL=qwen2.5:7b
   LLM_TIMEOUT_SECONDS=60
   ```
   Backend in Docker and Ollama on your PC? Use `http://host.docker.internal:11434/v1`.
4. **Check it.** From `backend/` (with the venv active):
   ```powershell
   python -m scripts.check_llm
   ```
   It tells you what is wrong in plain words (server not running, model not downloaded, model
   misreading requests) and ends with `OK` when it works.
5. **Restart the backend** and sign in as a principal (or a teacher). A round blue button with a sparkle
   appears at the bottom right. Try: "Tell all teachers the PTM is on Saturday at 10 am".

Tip: Ollama unloads a model after 5 idle minutes, so the next message is slow while it reloads. To keep
it loaded for longer, set `OLLAMA_KEEP_ALIVE=30m` (Windows: search "environment variables", add it
for your user, then restart Ollama).

## Who gets the assistant
- **New principals have every feature on by default**, including "Use AI Assistant". For principals
  created before this change, run `python -m app.db.init_db` once; it adds anything they lack and never
  turns back on a feature an admin switched off.
- **Teachers** use the assistant while an active principal of their school has it. An admin can switch it
  off for a school under **Manage Access**; the school loses it immediately.
- Admins do not use the chat.

## Choosing the model properly: the scoring check
`backend/tests/golden/assistant_phrases.jsonl` holds about 200 English phrases (leave, swap, notice, and
things the assistant should refuse) with the exact fields a correct model returns.

```powershell
cd backend
python -m scripts.eval_assistant --model qwen2.5:7b            # full run, a few minutes
python -m scripts.eval_assistant --model qwen2.5:3b --limit 40 # quick look
```

A model is accepted only if **every intent scores at least 90%** of its fields (exit code 0). A field
the model invents that the user never said counts as a mistake. If nothing passes, do not lower the bar:
try a larger model.

| Model | apply_leave | request_swap | publish_notice | unsupported | Result |
|---|---|---|---|---|---|
| qwen2.5:7b | _not run yet_ | | | | |
| llama3.1:8b | _not run yet_ | | | | |
| gemma2:9b | _not run yet_ | | | | |

`qwen2.5:7b` is only a **starting suggestion** until you have run the score on your own machine.

## If something doesn't work
| You see | Likely cause | Fix |
|---|---|---|
| No chat button | the assistant is off for this user | see `docs`: sign in as principal/teacher; run `init_db`; check Manage Access |
| "The assistant is unavailable right now" | model server not running, wrong URL, or too slow | run `python -m scripts.check_llm` |
| Slow first answer, then fast | model loading into memory | normal; see the keep-alive tip |
| Understands some requests, misreads others | model too small | try a larger one and run the scoring check |

## Limits worth knowing
- Messages: 500 characters; 20 per minute and 200 per day per user (kept in memory, so per server
  process; use a shared store if you run several workers).
- A proposal expires after 10 minutes and can be confirmed once.
- Notices go to all active teachers of the school; swaps stay requests until the colleague accepts.
