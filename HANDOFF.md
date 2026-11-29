# Developer Handoff

**Written for:** the next developer taking over this codebase. It explains the database migration (what changed and why), the data model, how the pieces fit together, and where the sharp edges are. Pair it with [README.md](README.md) (setup) and [ARCHITECTURE.md](ARCHITECTURE.md) (game/negotiation mechanics).

---

## What changed in the database migration

Before, the backend kept **active games in an in-memory dict** (`SESSIONS`) and **collected records in append-only JSONL files**, and read instructor settings from **process-global variables**. Consequences: games were lost on every restart, and an instructor editing settings changed games already in progress.

Now:

1. **PostgreSQL is the source of truth.** Active game state, records, and global settings all live in the DB. Games survive restarts automatically — each request loads the session from the DB, mutates it, and saves it back.
2. **Per-game settings snapshot.** When a game starts it copies the current economic + negotiation settings into its own row. Simulation and AI read that snapshot, so later instructor edits only affect *new* games.
3. **Password-authenticated accounts** with `student_id`/`section`, replacing the anonymous name+UUID identity. Records are tied to real learners.
4. **Structured logging + an `event_logs` table** trace student actions.

---

## Tech stack additions

- **SQLAlchemy 2.0** (sync ORM) + **psycopg 3** (Postgres driver)
- **Alembic** (schema migrations)
- **pydantic-settings** (`app/core/settings.py` — single source for all config/env)
- **passlib[bcrypt]** + **PyJWT** (auth)

---

## Code map (new / changed)

```
backend/
  app/
    core/settings.py          # all env/config (DATABASE_URL, JWT_SECRET, ...)
    db/
      base.py                 # Declarative Base + JSON/JSONB variant type
      session.py              # engine, SessionLocal, get_db() dependency
      models.py               # all ORM tables
      repositories.py         # GameState <-> rows mapping + per-session lock
    auth/
      security.py             # bcrypt hashing + JWT
      deps.py                 # current_account / optional_account / require_instructor
      routes.py               # /auth/register, /auth/login, /auth/me
    services/
      config_store.py         # DB-backed global config (+ seeding + audit)
      storage_service.py      # record queries + CSV exports (now DB-backed)
      events.py               # log_event() -> event_logs + urp.events logger
      config_service.py       # legacy file loader (seed/fallback only)
      ai_service.py           # reads per-game snapshot (falls back to globals)
      negotiation_service.py  # supplier_evaluate_contract(..., params)
    routes/
      game.py                 # start/state/order/summary/end-early (DB-backed)
      negotiation.py          # propose/chat/accept (DB-backed, locked)
      config.py               # instructor-gated DB config + audit
      records.py              # instructor CSV/summary from DB
      participants.py         # deprecated -> 410 (use /auth/register)
    logging_config.py         # dictConfig (console + rotating file, JSON option)
    main.py                   # lifespan (create/seed), auth router, access-log middleware
  alembic/                    # migration env + versions/0001_initial_schema.py
  scripts/
    seed.py                   # seed config singletons from files
    import_jsonl.py           # import legacy storage/*.jsonl into the DB
  docker-compose.yml          # local Postgres
  tests/                      # DB-backed unittest suite (SQLite)
  simulation/core.py          # GameState gained economic_params + negotiation_config
```

---

## Data model

| Table | Purpose | Key columns |
|---|---|---|
| `accounts` | learners + instructors | `id` (uuid), `role`, `name`, `email` (unique), `student_id` (unique), `section`, `password_hash` |
| `game_sessions` | durable active/finished game state | `id` (=session_id), `account_id`→accounts, `status`, round/profit/aggregate fields, current contract (flattened), **`econ_*` snapshot**, **`negotiation_config_snapshot`** (JSON), `historical_demands` (JSON), transient negotiation buffer (`negotiation_draft_contract`, `negotiation_chat_history`, `negotiation_offer_version`, `current_negotiation_start_time`) |
| `round_results` | one row per order placed | `session_id`→sessions, `round_index`, order/demand/flows, full profit breakdown, contract terms, `logged_at` |
| `negotiations` | one completed negotiation | `session_id`→sessions, `final_decision`, final-contract fields, `start_time`/`end_time` |
| `negotiation_messages` | chat lines within a negotiation | `negotiation_id`→negotiations, `ordinal`, `role`, `content` |
| `economic_config` | singleton: current global economic params + default demand | 6 params + `default_demand_history` (JSON) |
| `negotiation_config` | singleton: current global negotiation config | types, length range, prompt, example dialog |
| `config_audit` | who changed global config, when | `changed_by`→accounts, `kind`, `old_value`, `new_value` |
| `event_logs` | student-action trace | `ts`, `account_id`, `session_id`, `event_type`, `payload` |

**Participant records stay separate and retrievable:** each learner is one `accounts` row (keyed by unique `student_id`), and every `round_results` / `negotiations` row links back through `game_sessions.account_id`. Instructors retrieve them via the gated endpoints (below) or SQL. Two learners' records never mix because they hang off different `account_id`s. A nullable `account_id` supports anonymous/legacy games.

---

## Request flow (game)

`start` inserts a `game_sessions` row, snapshotting the current economic params + negotiation config. `state`/`order`/`negotiate`/`chat`/`accept` call `repositories.load_game_state()` → mutate the `GameState` dataclass → `save_game_state()` (+ `record_round` / `record_negotiation`) → `db.commit()`. Mutating ops run inside `repositories.session_lock(session_id)` (per-session, in-process) **and** load the row `FOR UPDATE` (cross-process). The monotonic `negotiation_offer_version` is the optimistic token that 409s a stale accept/reject.

---

## Auth & roles

- `POST /auth/register` (name + password + email and/or student_id + section) → `{token, account}`. Instructor role is granted only with the correct `INSTRUCTOR_ACCESS_CODE` or an email in `INSTRUCTOR_EMAILS`.
- `POST /auth/login` (identifier = email or student_id) → `{token, account}`.
- Bearer JWT sent as `Authorization: Bearer <token>`; the frontend stores it in `localStorage` and attaches it to every request.
- Instructor endpoints (`/config/*` mutations, `/records/*`) use `require_instructor`, which accepts an instructor-role token **or** the legacy `INSTRUCTOR_ACCESS_CODE` (header `X-Instructor-Code` or `?code=`) during the transition.

**Learner identification approach (faculty verification):** students self-register with a `student_id` (and section); faculty match records to the roster by that ID. This is roster-matching, not identity proofing — there is no email verification or SSO. If stronger assurance is needed, the natural next step is institutional SSO (out of current scope).

---

## Instructor data access

- `GET /records/summary` — counts + recent participants/rounds
- `GET /records/participants.csv`, `/records/rounds.csv`, `/records/chat-logs.csv`
- All gated by `require_instructor`. CSVs are generated from the DB and preserve the original column sets.

---

## Logging

`app/logging_config.py` configures stdlib logging (console + rotating file under `LOG_DIR`, JSON when `LOG_JSON=true`). Channels: `urp.access` (one line per request with a correlation id), `urp.events` (student actions), plus startup. `app/services/events.log_event()` writes both a log line and an `event_logs` row (login, game start, order, negotiate, decide, config edits).

---

## Running & testing

- Local: `docker compose up -d` → `uvicorn app.main:app --reload` (auto-creates tables + seeds config in dev).
- Tests: `python -m unittest discover -s tests -t . -v` (SQLite, no Postgres needed; the `-t .` flag is required so `tests/__init__.py` points the app at the test DB). Coverage includes the negotiation offer-version/concurrency suite, personality propagation, **restart-restore**, **per-game settings isolation**, and the auth flow.

---

## Known sharp edges / gotchas

- **`AUTO_CREATE_TABLES`**: true in dev (creates tables from models on startup); set **false** in production and use Alembic, or the two schema paths can conflict.
- **SQLite vs Postgres**: tests use SQLite; `FOR UPDATE` is a no-op there, and `JSONB` degrades to `JSON`. Multi-worker production **must** use Postgres for the row lock to matter.
- **Per-session lock is in-process.** With multiple workers, the DB row lock is what provides cross-process safety; the in-process lock only serializes within one worker.
- **Config snapshot is one-directional.** Editing global config never rewrites existing `game_sessions` snapshots (by design). If you ever need to retro-apply settings, do it explicitly.
- **Legacy `config_service.load_negotiation_config()`** still reads the JSON file; it is only a seed/fallback. The authoritative config is in the DB via `config_store`.
- **AI history context** in prompts still uses the global demand history for some fallback paths; the *game math* uses the snapshot. Not a correctness issue, but tidy it if you touch prompts.
- **`simulation/core.py` global `DEFAULT_PARAMS`/`DEFAULT_HISTORY`** remain (file-based) as the ultimate fallback for `simulate_round` when a `GameState` has no snapshot (standalone/legacy). Normal DB-created games always carry a snapshot.

---

## Suggested next steps

- Instructor progress dashboard (read directly from `event_logs` / `round_results`).
- Tighten CORS to the real domain.
- Optional: migrate demand-history scenario CSVs into the DB too (currently still files).
- Optional: email verification or SSO if stronger learner identity is required.
