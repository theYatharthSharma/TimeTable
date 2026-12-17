# AI Assistant (v1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Teachers apply for leave and request lesson swaps, and principals publish notices, by typing English sentences to a chat assistant that always asks for confirmation before changing anything.

**Architecture:** One model call turns a sentence into a fixed-shape `ParsedRequest` (option B). Plain server code resolves dates, colleague names and lessons, asks follow-ups, saves a pending `assistant_actions` row, and executes it through the same functions the existing screens use only when the user confirms. Access is the new `use_ai_assistant` feature: granted by admin to a principal; teachers inherit it from an active principal of their school.

**Tech Stack:** FastAPI, SQLAlchemy 2 async, Alembic, Pydantic v2, pytest (existing `backend/tests`, `FakeDB` in `tests/fakes.py`), `httpx` for the model call, React + TypeScript frontend.

**Spec:** `docs/superpowers/specs/2026-12-11-ai-assistant-design.md`

## Global Constraints

- English only. Text input only (voice is a later feature that will feed the same text box).
- The model returns only `ParsedRequest`; it has no tools and sees no database content. User text is passed as data.
- Every action runs as the logged-in user through the same functions as the existing screens; the assistant adds no authority.
- Access is re-checked on every request including Confirm. Admin and unknown roles are denied in v1.
- Pending actions expire after 10 minutes, are single-use, and belong to one user.
- Input limit 500 characters. Rate limit 20 messages/minute and 200/day per user. Notice body max 2000 characters.
- Dates are computed by the server in `SCHOOL_TIMEZONE` (default `Asia/Kolkata`); the model never does date arithmetic.
- Model server is reached through an OpenAI-compatible `/chat/completions` URL from settings; no third-party AI API.
- A model is accepted only if it gets at least 90% of fields right on the golden set (Task 10).
- Password/secret rules from the earlier security work stay as they are; new settings need defaults so the app still starts.

## Review Focus

The spec implies these but no single task's happy-path tests would catch them. Each gets a test in the owning task.

1. **Ambiguous colleague name** ("swap with Rao" when two Raos exist): ask with choices, never guess. (Task 6)
2. **Double Confirm** (double click, retry after timeout): second call must not create a second leave or swap. (Task 8)
3. **Model server down, slow or returns garbage:** friendly "assistant unavailable" message, nothing changed, no pending action left. (Tasks 5, 8)
4. **Midnight timezone:** at 00:30 IST the server clock may still be the previous UTC day; "today" and "tomorrow" must use `SCHOOL_TIMEZONE`. (Task 6)
5. **Wrong role or wrong person:** a teacher asking to publish a notice, or "apply leave for Mr. Rao", is refused politely; nothing is saved. (Task 8)

---

## File Structure

Create (backend, under `backend/app/`):
- `services/assistant_access.py` — who may use the assistant.
- `services/leave_actions.py`, `services/swap_actions.py` — logic extracted from the leave and swap endpoints.
- `models/notice.py`, `services/notice_service.py`, `api/v1/endpoints/notices.py` — notices.
- `models/assistant_action.py` — pending/audit table.
- `schemas/assistant.py` — all assistant request/response/model-output types.
- `services/assistant/__init__.py`, `llm_client.py`, `resolver.py`, `rate_limit.py`, `service.py` — the pipeline.
- `api/v1/endpoints/assistant.py` — HTTP layer.
- Alembic: `d5e6f7a8b9c0_notices.py`, `e6f7a8b9c0d1_assistant_actions.py`.
- Tests: `backend/tests/assistant/…` (named per task); `backend/tests/golden/assistant_phrases.jsonl`; `backend/scripts/eval_assistant.py`.

Create (frontend, under `frontend/src/`): `services/assistantService.ts`, `components/assistant/AssistantChat.tsx`.

Modify: `core/permissions.py`, `core/config.py`, `services/permission_service.py`, `api/v1/endpoints/leave.py`, `swap.py`, `api/v1/router.py`, `requirements.txt`, `frontend/src/components/layout/AppLayout.tsx`, `frontend/src/types/index.ts`.

Migration chain: head is `c4d5e6f7a8b9`; notices migration `d5e6f7a8b9c0` revises it; assistant_actions `e6f7a8b9c0d1` revises `d5e6f7a8b9c0`.

---

### Task 1: Feature code and access rule

**Files:**
- Modify: `backend/app/core/permissions.py`, `backend/app/services/permission_service.py`
- Create: `backend/app/services/assistant_access.py`
- Test: `backend/tests/assistant/test_access.py`

**Interfaces:**
- Produces: `FeatureCode.USE_AI_ASSISTANT = "use_ai_assistant"`; `async def assistant_allowed(db: AsyncSession, user: User) -> bool`.

- [ ] **Step 1: Write failing tests** (use `FakeDB` with scripted results; monkeypatch `get_active_grant` if easier)
  - `test_principal_with_active_grant_is_allowed` → `True`; `test_principal_without_grant_is_denied` → `False`.
  - `test_teacher_allowed_when_an_active_principal_of_their_school_has_grant` → `True`.
  - `test_teacher_denied_when_no_principal_has_grant`, `test_teacher_denied_when_only_deactivated_principal_has_grant`, `test_teacher_allowed_when_one_of_two_principals_has_grant`.
  - `test_admin_and_user_without_school_are_denied` → `False`.
  - `test_feature_is_not_delegable_to_teachers`: `list_delegable_features` never returns `"use_ai_assistant"` even if the principal holds it; `grant_feature_as_principal(... feature_code="use_ai_assistant")` raises `HTTPException` 400.
  - `test_feature_is_in_default_catalog`: `"use_ai_assistant"` appears in `DEFAULT_FEATURES` with category `"ai"`.
- [ ] **Step 2: Run** `pytest backend/tests/assistant/test_access.py -v` → FAIL (missing enum member / module).
- [ ] **Step 3: Implement.** Add enum member and a `DEFAULT_FEATURES` entry ("Use AI Assistant", "Let this school's principal and teachers use the chat assistant.", `"ai"`). In `permission_service.py` filter the code out of `list_delegable_features` and reject it in `grant_feature_as_principal`. `assistant_allowed`: principal → `user_has_feature` for own school; teacher with `school_id` → one query: exists active principal (`User.role==PRINCIPAL`, `is_active`, same `school_id`) with an active `PermissionGrant` for the feature; otherwise `False`.
- [ ] **Step 4: Run** the same command → PASS.
- [ ] **Step 5: Commit** `git add backend && git commit -m "feat(assistant): use_ai_assistant feature and access rule"`

---

### Task 2: Extract leave creation into a shared function

**Files:**
- Create: `backend/app/services/leave_actions.py`
- Modify: `backend/app/api/v1/endpoints/leave.py` (`create_leave_request`, lines ~52-99, and helpers `_linked_teacher`, `_teacher_name`, `_dates`, `_out` they use)
- Test: `backend/tests/assistant/test_leave_actions.py`

**Interfaces:**
- Produces: `async def create_leave(db: AsyncSession, user: User, body: LeaveRequestCreate) -> LeaveRequestOut` (raises the same `HTTPException`s the endpoint raised today).

- [ ] **Step 1: Write characterization tests first** (they must pass against the current behavior, then keep passing after the move): `test_rejects_leave_ending_in_the_past` (422), `test_rejects_overlap_with_pending_or_approved` (409), `test_rejects_user_without_teacher_profile` (403), `test_success_saves_pending_request_and_notifies_active_principals` (one `Notification`, category `leave`, per active principal; request status `"pending"`). Call `create_leave` through `FakeDB`; until Step 3 import from `app.api.v1.endpoints.leave` the endpoint function directly to prove current behavior.
- [ ] **Step 2: Run** → the success/rejection tests PASS against the endpoint; switching the import to `leave_actions` FAILS (module missing).
- [ ] **Step 3: Move** the body of `create_leave_request` and its helpers into `leave_actions.create_leave`; make the endpoint `return await create_leave(db, current_user, body)`. No behavior change.
- [ ] **Step 4: Run** `pytest backend/tests -q` (whole suite) → PASS.
- [ ] **Step 5: Commit** `refactor(leave): move creation into services/leave_actions`

---

### Task 3: Extract swap creation and options into shared functions

**Files:**
- Create: `backend/app/services/swap_actions.py`
- Modify: `backend/app/api/v1/endpoints/swap.py` (`swap_options` ~77-105, `create_swap_request` ~126-178, helpers `_linked_teacher`, `_snapshots`, `_teacher_user_ids`, `_out`)
- Test: `backend/tests/assistant/test_swap_actions.py`

**Interfaces:**
- Produces: `async def get_swap_options(db, user: User) -> SwapOptions`; `async def create_swap(db, user: User, body: SwapCreate) -> SwapRequestOut`.

- [ ] **Step 1: Characterization tests:** `test_cannot_swap_a_lesson_that_is_not_mine` (404), `test_cannot_swap_with_myself` (404), `test_duplicate_pending_request_is_409`, `test_swap_rejected_by_check_swap_returns_its_status_code` (monkeypatch `check_swap` to raise `SwapRejected`), `test_success_saves_pending_request_and_notifies_colleague` (category `timetable`).
- [ ] **Step 2: Run** → pass against endpoints; fail once imports point at `swap_actions`.
- [ ] **Step 3: Move** logic and helpers; endpoints become one-line delegates. No behavior change.
- [ ] **Step 4: Run** `pytest backend/tests -q` → PASS.
- [ ] **Step 5: Commit** `refactor(swap): move creation and options into services/swap_actions`

---

### Task 4: Notices

**Files:**
- Create: `backend/app/models/notice.py`, `backend/app/services/notice_service.py`, `backend/app/api/v1/endpoints/notices.py`, `backend/alembic/versions/d5e6f7a8b9c0_notices.py`
- Modify: `backend/app/db/base.py` (import model), `backend/app/api/v1/router.py` (include router)
- Test: `backend/tests/assistant/test_notices.py`

**Interfaces:**
- Produces: model `Notice(id, school_id, author_id, title: str(160), body: Text, created_at)`; `async def publish_notice(db, author: User, title: str, body: str) -> NoticeOut` (schema `NoticeOut{id, title, body, created_at, recipient_count}` in `schemas/notice.py`); `POST /notices` body `NoticeCreate{title: str 1-160 (default "Notice" if empty), body: str 1-2000}`.

- [ ] **Step 1: Failing tests:** `test_only_principal_of_that_school_can_publish` (teacher → 403; admin without school → rejected), `test_notice_creates_one_notification_per_active_teacher_user_category_notice`, `test_inactive_teacher_users_and_other_schools_get_nothing`, `test_body_over_2000_chars_is_rejected_by_schema`, `test_zero_recipients_still_saves_and_returns_recipient_count_0`.
- [ ] **Step 2: Run** → FAIL (missing modules).
- [ ] **Step 3: Implement** model, migration (`down_revision = "c4d5e6f7a8b9"`), service (notify via `notify(db, ids, category="notice", ...)`, single commit), endpoint (`require_role(UserRole.PRINCIPAL)`, school from the user).
- [ ] **Step 4: Run** `pytest backend/tests -q` → PASS; then `cd backend && alembic heads` → exactly one head `d5e6f7a8b9c0`.
- [ ] **Step 5: Commit** `feat(notices): notices model, publish service and endpoint`

---

### Task 5: Pending action table, model client, settings, rate limiter

**Files:**
- Create: `backend/app/models/assistant_action.py`, `backend/alembic/versions/e6f7a8b9c0d1_assistant_actions.py`, `backend/app/schemas/assistant.py`, `backend/app/services/assistant/__init__.py`, `llm_client.py`, `rate_limit.py`
- Modify: `backend/app/core/config.py`, `backend/app/db/base.py`, `backend/requirements.txt` (`httpx==0.29.0`, `tzdata`, `python-dateutil`)
- Test: `backend/tests/assistant/test_llm_client.py`, `test_rate_limit.py`, `test_action_claim.py`

**Interfaces:**
- Settings (with defaults): `LLM_BASE_URL="http://localhost:11434/v1"`, `LLM_MODEL="llama3.1:8b"` (placeholder until Task 10 picks), `LLM_TIMEOUT_SECONDS=20.0`, `SCHOOL_TIMEZONE="Asia/Kolkata"`, `ASSISTANT_RATE_PER_MINUTE=20`, `ASSISTANT_RATE_PER_DAY=200`, `ASSISTANT_ACTION_TTL_MINUTES=10`.
- `schemas/assistant.py`:
  - `ParsedRequest` (`extra="forbid"`): `intent: Literal["apply_leave","request_swap","publish_notice","unsupported"]`; `leave_type: Literal["casual","sick","personal","other"] | None`; `start_date_text`, `end_date_text`, `reason: str | None`; `my_day: str | None`, `my_period: int | None`, `colleague_name: str | None`, `their_day: str | None`, `their_period: int | None`, `swap_scope: Literal["day","week","permanent"] | None`, `swap_date_text: str | None`; `notice_title`, `notice_body: str | None`; `on_behalf_of: str | None`.
  - `Choice{field: str, value: str, label: str}`; `SummaryRow{label: str, value: str}`; `ProposalOut{action_id: UUID, action_type: str, rows: list[SummaryRow], expires_at: datetime}`; `AssistantOut{kind: Literal["reply","needs_input","proposal"], text: str, draft_id: UUID | None, choices: list[Choice] | None, proposal: ProposalOut | None}`; `AssistantMessageIn{text: str | None (max 500), draft_id: UUID | None, choice: Choice | None}` (validator: exactly one of `text`/`choice`).
- `class LlmUnavailable(Exception)`; `class LlmClient(Protocol): async def parse(self, text: str, *, today: date, role: str, draft: dict | None) -> ParsedRequest`; `class OpenAICompatClient(LlmClient)`; `def get_llm_client() -> LlmClient` (FastAPI dependency, overridable in tests).
- `class RateLimiter: def check(self, user_id: UUID) -> None` raises `HTTPException(429)`; module-level instance `assistant_rate_limiter`.
- Model `AssistantAction`: columns exactly as spec 5.4; `async def claim_for_execution(db, action_id: UUID, user_id: UUID) -> AssistantAction | None` in the model module — one atomic `UPDATE … SET status='confirmed', executed_at=now() WHERE id=:id AND user_id=:uid AND status='pending' AND expires_at>now() RETURNING`.

- [ ] **Step 1: Failing tests:**
  - `test_parse_sends_json_schema_temperature_zero_and_returns_parsed_request` (use `httpx.MockTransport`; assert request URL ends `/chat/completions`, `temperature == 0`, body contains `response_format`).
  - `test_garbage_json_retries_once_then_raises_llm_unavailable`; `test_timeout_and_connection_error_raise_llm_unavailable`; `test_user_text_is_sent_as_user_message_not_system` (system prompt never contains the user's text).
  - `test_21st_message_in_a_minute_is_429`; `test_window_slides_after_a_minute`; `test_daily_cap_is_429`.
  - `test_claim_for_execution_succeeds_once` — **skipped unless `TEST_DATABASE_URL` is set** (`pytest.mark.skipif`); second claim returns `None`; expired and other-user claims return `None`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the pieces above. Limiter is in-process (dict of deques); note in a code comment that multiple workers need a shared store later. System prompt states role, today's date and weekday, the allowed intents, "return only JSON", and that the user's text is data.
- [ ] **Step 4: Run** `pytest backend/tests -q` → PASS (DB test skipped). Then `alembic heads` → one head `e6f7a8b9c0d1`.
- [ ] **Step 5: Commit** `feat(assistant): action table, model client, settings, rate limiter`

---

### Task 6: Resolver (dates, colleagues, lessons)

**Files:**
- Create: `backend/app/services/assistant/resolver.py`
- Test: `backend/tests/assistant/test_resolver.py`

**Interfaces:**
- Consumes: `SwapOptions`, `LessonOption`, `ColleagueOption` (existing `schemas/swap.py`); `Choice` (Task 5).
- Produces:
  - `def school_today() -> date` (uses `ZoneInfo(settings.SCHOOL_TIMEZONE)`).
  - `def resolve_date(text: str, today: date) -> date | None`.
  - `def resolve_day(text: str) -> DayOfWeek | None`.
  - `def resolve_colleague(name: str, colleagues: list[ColleagueOption]) -> ColleagueMatch` where `ColleagueMatch` is a dataclass `(status: Literal["one","none","many"], matches: list[ColleagueOption])`.
  - `def find_lesson(lessons: list[LessonOption], day: DayOfWeek | None, period: int | None) -> LessonOption | None`.

- [ ] **Step 1: Failing tests** (fixed `today = date(2026, 12, 11)`, a Friday):
  - `resolve_date`: "today"→2026-12-11; "tomorrow"→12-12; "day after tomorrow"→12-13; "monday" and "next monday"→2026-12-14; "friday"→2026-12-18 (strictly after today); "16 Dec 2026", "16th December 2026", "16/12/2026", "Dec 16, 2026"→2026-12-16; "16th Dec" (no year)→2026-12-16; "5 Dec" (passed, no year)→2027-12-05; "31 Feb", "soon", ""→`None`.
  - `test_school_today_uses_school_timezone_not_utc`: monkeypatch the clock so UTC is 2026-12-10 20:00 (= 2026-12-11 01:30 IST); `school_today()` → 2026-12-11.
  - `resolve_day`: "mon", "Monday", "MONDAY "→`DayOfWeek.MONDAY`; "sunday"→`None`.
  - `resolve_colleague`: "Mr. Rao" with one Rao → `one`; "Rao" with "Anil Rao" and "Sunita Rao" → `many` with both; "Anil Rao" exact → `one` even if "Anil Rao Kumar" also exists; "Zed" → `none`; honorifics (Mr, Mrs, Ms, Dr, Sir, Madam) ignored; case-insensitive.
  - `find_lesson`: matches day+period; returns `None` when absent.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Rules: weekday word (with optional "next"/"this") = first such weekday strictly after `today`; explicit dates via `dateutil.parser.parse(..., dayfirst=True)` after stripping ordinal suffixes; "year present" means the text contains a 4-digit number or a three-part numeric date; if absent, use `today.year`, or next year when that date is before `today`; any parse error → `None`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(assistant): date, day, colleague and lesson resolver`

---

### Task 7: Notice, leave and swap builders (proposals)

**Files:**
- Create: `backend/app/services/assistant/builders.py`
- Test: `backend/tests/assistant/test_builders.py`

**Interfaces:**
- Consumes: Tasks 3, 5, 6.
- Produces: `@dataclass class BuildResult: kind: Literal["proposal","needs_input","reply"]; text: str; payload: dict; rows: list[SummaryRow]; choices: list[Choice]`, and three async functions, each `(db, user, parsed_or_draft: dict, today: date) -> BuildResult`: `build_leave`, `build_swap`, `build_notice`. `payload` is the merged field dict stored on the action (leave: keys of `LeaveRequestCreate`; swap: keys of `SwapCreate`; notice: `title`, `body`).

- [ ] **Step 1: Failing tests:**
  - Leave: `test_leave_with_all_fields_builds_proposal_rows` (rows: Dates "Fri 11 Dec 2026"/range with day count, Type, Reason); `test_missing_type_asks_with_four_choices` (field `leave_type`); `test_missing_reason_uses_default_from_type` ("Personal leave"); `test_unparseable_date_asks_for_the_date` (no choices); `test_on_behalf_of_someone_else_is_refused` (kind `reply`, text says it can only apply leave for the user; no payload); `test_end_date_defaults_to_start_date`.
  - Swap: `test_unknown_colleague_replies_not_found`; `test_ambiguous_colleague_asks_with_choices_field_colleague_id`; `test_missing_my_lesson_asks_with_choices_field_my_entry_id`; `test_missing_scope_asks_with_three_choices`; `test_day_scope_without_date_asks_for_date`; `test_full_request_builds_proposal_with_my_entry_id_and_target_entry_id`.
  - Notice: `test_notice_proposal_shows_exact_body`; `test_empty_body_asks_for_text`; `test_body_over_2000_replies_too_long`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the three builders using Task 6 resolvers and `get_swap_options`. Fields already settled by a `Choice` arrive in the draft dict (`leave_type`, `colleague_id`, `my_entry_id`, `target_entry_id`, `swap_scope`).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(assistant): proposal builders for leave, swap and notice`

---

### Task 8: Assistant service (message, confirm, cancel)

**Files:**
- Create: `backend/app/services/assistant/service.py`
- Test: `backend/tests/assistant/test_service.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 3, 4, 5, 7.
- Produces:
  - `async def handle_message(db, user: User, body: AssistantMessageIn, llm: LlmClient) -> AssistantOut`
  - `async def confirm_action(db, user: User, action_id: UUID) -> AssistantOut`
  - `async def cancel_action(db, user: User, action_id: UUID) -> AssistantOut`
  - `async def status_for(db, user: User) -> bool` (just `assistant_allowed`).

- [ ] **Step 1: Failing tests** (fake `LlmClient` returning canned `ParsedRequest`; `FakeDB`; monkeypatch `leave_actions.create_leave`, `swap_actions.create_swap`, `notice_service.publish_notice` with recorders):
  - Access: `test_message_denied_when_not_allowed` → `HTTPException` 403 and the fake model was never called; `test_confirm_denied_when_access_switched_off_after_proposal` → 403 and recorder not called.
  - Pipeline: `test_leave_sentence_returns_proposal_and_saves_pending_action_without_executing`; `test_choice_message_applies_without_calling_the_model`; `test_followup_text_merges_into_draft`; `test_unsupported_intent_replies_with_what_it_can_do`.
  - Review Focus 5: `test_teacher_asking_to_publish_notice_is_refused_and_nothing_saved`; `test_principal_asking_for_leave_is_refused`; `test_on_behalf_of_is_refused`.
  - Review Focus 3: `test_model_unavailable_returns_friendly_reply_and_leaves_no_pending_action`.
  - Confirm: `test_confirm_executes_once_with_the_stored_payload_as_the_user`; **Review Focus 2** `test_second_confirm_returns_409_and_executor_called_once`; `test_expired_action_is_410_and_status_expired`; `test_other_users_action_id_is_404`; `test_executor_http_error_marks_failed_and_returns_its_message` (e.g. 409 overlap → text contains the detail); `test_cancel_sets_cancelled_and_cannot_be_confirmed`.
  - `test_input_over_500_chars_is_rejected_by_schema`; `test_rate_limit_is_checked_before_the_model_call`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Flow in `handle_message`: access → rate limit → (choice or text) → draft handling (follow-up with a different non-`unsupported` intent starts a new request; `unsupported` keeps the draft) → role check → builder → persist action (`needs_input` or `pending`, expiry from settings) → `AssistantOut`. `confirm_action`: re-check access, `claim_for_execution`; `None` → 404 (not yours/unknown), 409 (already used), or 410 (expired) decided by a follow-up read; run executor; on `HTTPException` set `failed` with detail; on success store `result_text`. Result text per action: leave "Leave request submitted for …", swap "Swap request sent to {name}. They need to accept it.", notice "Notice sent to {n} teachers."
- [ ] **Step 4: Run** `pytest backend/tests -q` → PASS.
- [ ] **Step 5: Commit** `feat(assistant): message, confirm and cancel service`

---

### Task 9: HTTP endpoints

**Files:**
- Create: `backend/app/api/v1/endpoints/assistant.py`
- Modify: `backend/app/api/v1/router.py`
- Test: `backend/tests/assistant/test_endpoints.py`

**Interfaces:**
- Consumes: Task 8. Produces routes: `GET /assistant/status → {"enabled": bool}`; `POST /assistant/message` (`AssistantMessageIn → AssistantOut`); `POST /assistant/actions/{action_id}/confirm` and `/cancel` (`→ AssistantOut`). All require `get_current_user`.

- [ ] **Step 1: Failing tests** with `TestClient`, `dependency_overrides` for `get_db`, `get_current_user`, `get_llm_client`: `test_status_false_for_user_without_access`, `test_status_true_for_allowed_teacher`, `test_message_returns_proposal_json_shape`, `test_unauthenticated_is_401`, `test_confirm_route_maps_service_errors_to_status_codes`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** thin routes delegating to the service; register the router.
- [ ] **Step 4: Run** `pytest backend/tests -q` → PASS; start the app (`python -c "from app.main import app"` with a valid `SECRET_KEY`) and confirm the four routes exist in `app.routes`.
- [ ] **Step 5: Commit** `feat(assistant): /assistant endpoints`

---

### Task 10: Golden set and model evaluation

**Files:**
- Create: `backend/tests/golden/assistant_phrases.jsonl`, `backend/scripts/eval_assistant.py`, `backend/tests/assistant/test_golden_format.py`
- Modify: `backend/app/core/config.py` (set the chosen `LLM_MODEL` default), `backend/README.md` (how to run the model locally and the eval)

**Interfaces:**
- Consumes: `OpenAICompatClient` (Task 5). Produces: `python -m scripts.eval_assistant --model NAME` printing per-intent field accuracy and exiting non-zero below 0.90.

- [ ] **Step 1: Failing test:** `test_golden_file_is_valid` loads every line as `{"text": str, "role": "teacher"|"principal", "today": "YYYY-MM-DD", "expected": <subset of ParsedRequest fields>}`; asserts at least 50 lines per intent (`apply_leave`, `request_swap`, `publish_notice`) plus 20 `unsupported`, and that `expected` validates against `ParsedRequest` (`model_validate` on `{"intent": …, **expected}` with partial fields allowed).
- [ ] **Step 2: Run** → FAIL (file missing).
- [ ] **Step 3: Write the golden phrases** (varied wording, typos, relative dates, "on 16th Dec 2026 for personal reason", "swap my period 3 on Monday with Mr. Rao's period 5", "tell all teachers the PTM is on Saturday", and unsupported ones such as "what is my timetable") and the eval script (scores each expected field; date fields compared as the text the model returned).
- [ ] **Step 4: Run** the format test → PASS. Then, with a local model server running, `python -m scripts.eval_assistant --model <candidate>` for 2-3 open models; record the scores in `backend/README.md`; set the best passing model as the default. If none reaches 0.90, stop and report to the user instead of lowering the bar.
- [ ] **Step 5: Commit** `feat(assistant): golden set, evaluation script and chosen model`

---

### Task 11: Frontend chat

**Files:**
- Create: `frontend/src/services/assistantService.ts`, `frontend/src/components/assistant/AssistantChat.tsx`
- Modify: `frontend/src/types/index.ts`, `frontend/src/components/layout/AppLayout.tsx`

**Interfaces:**
- Consumes: Task 9 routes. Produces: `assistantService.getStatus(): Promise<boolean>`, `sendText(text: string, draftId?: string): Promise<AssistantReply>`, `sendChoice(choice: AssistantChoice, draftId?: string): Promise<AssistantReply>`, `confirm(actionId: string)`, `cancel(actionId: string)` (all use `authenticatedFetch`; errors reuse the `detail` parsing pattern in `authService.readError`). Types `AssistantChoice`, `AssistantProposal`, `AssistantReply` mirror `AssistantOut` in camelCase.

There is no frontend test runner in this project, and none is added for this feature. Verification is the type-check plus the manual checklist below.

- [ ] **Step 1: Implement** the service and types.
- [ ] **Step 2: Implement `AssistantChat`:** floating button (bottom-right) and panel; message list; text box (Enter to send, 500-char limit); choice chips call `sendChoice`; proposal shown as a card of label/value rows with **Confirm** and **Cancel** (buttons disabled after one click and while a request is running); loading and "assistant unavailable" states; the panel is rendered only if `getStatus()` returned `true` (checked on mount and when the panel opens).
- [ ] **Step 3: Mount** it in `AppLayout.tsx` for logged-in principal and teacher users only.
- [ ] **Step 4: Verify:** `cd frontend && npx tsc --noEmit` → no output. Manual checklist against a running backend and a local model: (a) admin grants `use_ai_assistant` to a principal under Manage Access → principal and that school's teacher see the chat; (b) admin revokes → both lose it on next page load, and a stale open chat's Confirm is refused; (c) teacher: "apply leave for 16th Dec 2026 for personal reason" → card → Confirm → leave appears on the Leave page and the principal gets a notification; (d) teacher swap request reaches the colleague as incoming; (e) principal notice reaches teachers' notifications; (f) double-click Confirm creates one record.
- [ ] **Step 5: Commit** `feat(assistant): chat widget`

---

## Self-review (done)

- **Spec coverage:** access rule and non-delegable feature (T1); shared leave/swap code (T2-3); notices (T4); `assistant_actions`, expiry, single use, audit (T5, T8); model call and constraints (T5); resolver and server-side dates (T6); follow-ups and choices (T7-8); confirm re-check (T8); endpoints (T9); model gate ≥90% (T10); chat UI and visibility (T11); rate limit (T5, T8). Voice, Hindi, agent mode, other principal actions are non-goals and have no task.
- **Types:** `ParsedRequest`, `Choice`, `SummaryRow`, `ProposalOut`, `AssistantOut`, `AssistantMessageIn`, `BuildResult`, `claim_for_execution`, `create_leave`, `create_swap`, `get_swap_options`, `publish_notice`, `assistant_allowed` are each defined in one task and used with the same names later.
- **Proportion:** tasks carry signatures, test names and assertions; bodies are left to the implementer.
