# Fashion Supply Chain Simulation

An educational simulation where students learn supply chain contract negotiation by playing the role of a buyer negotiating with an AI-powered supplier.

## Project Overview

### What the Simulation Is

This is an interactive supply chain management game that simulates a fashion retail supply chain. Students act as buyers who must negotiate contracts with suppliers and make ordering decisions under demand uncertainty.

### Student's Role

Students play as the **buyer** in a supply chain:
- **Negotiate contracts** with an AI supplier, proposing terms like wholesale prices, buyback prices, contract length, and return caps
- **Place orders** each round, deciding how many units to order based on demand uncertainty
- **Analyze results** to understand how contract terms and ordering decisions affect profits

### Learning Objectives

The simulation teaches:
- **Contract mechanics**: How different contract types (buyback, revenue sharing, hybrid) affect profits
- **Negotiation skills**: Iterative discussion and compromise with a supplier
- **Decision-making under uncertainty**: Balancing risk and reward when demand is unpredictable
- **Supply chain dynamics**: Understanding the relationship between buyer and supplier profits
- **Performance analysis**: Using data to evaluate decisions and improve strategy

### How It Works (High Level)

1. **Negotiate a contract**: Student proposes contract terms (wholesale price, buyback price, caps, length, contract type). An AI supplier evaluates the proposal and either accepts it or rejects it. If rejected, the student can discuss terms in a chat interface to reach an agreement.

2. **Place orders**: With an active contract, the student places orders across multiple rounds. Each round:
   - Student decides order quantity (Q)
   - System generates realized demand (D) using historical data
   - Simulation calculates sales, returns, leftovers, and profits for both buyer and supplier

3. **View results**: After each round, students see detailed breakdowns of revenues, costs, and profits, how demand uncertainty affected outcomes, and cumulative performance across all rounds.

4. **Renegotiate**: When contracts expire, students must negotiate new contracts to continue playing.

For detailed information about the negotiation flow and contract mechanics, see [ARCHITECTURE.md](ARCHITECTURE.md).

## UI Overview

The interface is organized into three main tabs:

### Student Tab

The main gameplay interface:
- **Phase Banner**: Shows current game status (no game, needs contract, active contract, game over)
- **Contract Summary**: Displays active contract terms (prices, caps, length, remaining rounds)
- **Negotiation Section**: Form to propose contracts and chat with the AI supplier
- **Order Decision Section**: Form to place orders for each round
- **Round Results**: Detailed breakdown of the most recent round's outcomes
- **Demand History**: Chart and table showing historical demand patterns and game rounds
- **Cumulative Profits**: Running totals for buyer and supplier

### Instructor Tab

Configuration and monitoring tools:
- **Game Setup**: Start new games, set number of rounds, choose demand generation method
- **Economic Parameters**: Configure prices, costs, and salvage values
- **Demand History**: View and edit historical demand data
- **Negotiation Configuration**: Set constraints on contract types, lengths, and parameter ranges
- **Game Summary**: View complete game results and negotiation history

### Debug Tab

Technical information for troubleshooting:
- **Backend Health**: Check if the backend server is running
- **AI Status**: Verify AI provider configuration (OpenAI or DeepSeek)
- **Game State JSON**: Raw game state data
- **Summary Output**: Complete game summary data

## Period vs Round in Demand History
- **Period**: A time unit in the complete demand timeline, including both historical periods (pre-game demand data) and game rounds (demand values generated during gameplay)
- **Round**: An in-game decision step where the student places an order, the system generates realized demand, and the simulation calculates results

The demand history chart shows both historical periods and game rounds together. The UI labels historical data as "Period X" and game data as "Round X" to make this distinction clear. For detailed technical information, see [ARCHITECTURE.md](ARCHITECTURE.md).

## AI Usage

Supplier personality stays fixed for each game and guides both AI proposal evaluation and negotiation chat, including concessions and offered terms. The `POST /game/start` request accepts `personality`: `selfish` (supplier profit first), `fair` (balanced profit and risk), or `altruistic` (buyer benefit with a viable supplier margin). Omitted values default to `fair`; missing or unrecognized values in legacy game state also use fair behavior. The offline proposal evaluator uses the same personality selection with its existing acceptance thresholds.

This project uses AI in two ways:

1. **As part of the negotiation system**: The supplier is powered by AI (OpenAI or DeepSeek) to provide realistic, educational negotiation experiences. The AI evaluates contract proposals and engages in conversational negotiation.
   - **Note**: The OpenAI integration has not been fully tested in production. The system includes fallback logic that works without AI configured, and DeepSeek (via OpenRouter) has been used as an alternative provider.

2. **During development**: AI assistance was extensively used throughout the project lifecycle:
   - **Code organization**: AI helped reformat and reorganize the codebase for better structure and maintainability
   - **Documentation**: AI was used to generate comprehensive documentation, including this README and the ARCHITECTURE.md file
   - **Code generation**: AI assisted with generating boilerplate code, suggesting patterns, and filling knowledge gaps
   - **Final decisions**: All design choices, integration decisions, and architectural patterns remained developer-driven and were reviewed before implementation

## Getting Started (Students)

1. Open the app in your browser.
2. On first use, choose **Create account**: enter your **name**, **student ID** (and/or email), **section**, and a **password** (min 6 characters). Your student ID is how your instructor matches game records to you, so enter it exactly as your instructor asks.
3. On later visits, choose **Log in** with your email or student ID and your password. Your login persists across browser tabs until you log out or the session expires.
4. Play: negotiate a contract, place orders each round, and review your results.

Your account, games, orders, and negotiations are saved server-side, so a browser refresh or a server restart does not lose your progress.

## Running the Project (Local Development)

### Prerequisites

- Python 3.11+ (3.12 recommended)
- PostgreSQL 16 (easiest via Docker; see below)
- A modern web browser
- (Optional) OpenAI or OpenRouter API key for AI negotiation; without one, negotiation uses fallback logic

### 1. Start a local Postgres

The simplest path is Docker:

```bash
cd backend
docker compose up -d        # starts postgres:16 on localhost:5432 (user/pass/db = urp)
```

If you already have Postgres, create a database and user and set `DATABASE_URL` in `.env` instead.

> **Note on data persistence:** Locally, data lives in the Docker volume `urp_pgdata` and survives restarts until you run `docker compose down -v`. Long-term/production storage requires the VM/RDS Postgres described in [DEPLOYMENT.md](DEPLOYMENT.md).

### 2. Configure the backend

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env         # then edit .env
```

Key `.env` settings (see `.env.example` for the full list):

- `DATABASE_URL` — defaults to the docker-compose Postgres
- `JWT_SECRET` — set a long random value
- `INSTRUCTOR_ACCESS_CODE` — shared code for instructor record/config access (optional; instructor accounts also work)
- `INSTRUCTOR_EMAILS` — comma-separated emails auto-granted the instructor role on registration
- `OPENAI_API_KEY` / `OPENROUTER_API_KEY` — only one is needed; OpenRouter/DeepSeek is preferred when set

### 3. Create the database schema

For local development the app creates tables automatically on startup (`AUTO_CREATE_TABLES=true`). For a production-style setup, use migrations instead:

```bash
cd backend
alembic upgrade head          # create/update all tables (set AUTO_CREATE_TABLES=false)
python -m scripts.seed        # seed economic/negotiation config from the JSON files
```

(Optional) Import legacy JSONL data from a previous deployment:

```bash
python -m scripts.import_jsonl
```

### 4. Start the FastAPI server

```bash
cd backend
uvicorn app.main:app --reload
```

The backend runs on `http://localhost:8000`. On startup it ensures the schema exists and seeds the config singletons from the JSON/CSV files.

### 5. Open the frontend

1. Open `frontend/index.html` directly, or serve it: `python -m http.server` in `frontend/`.
2. The frontend auto-detects local vs. hosted: locally it calls `http://127.0.0.1:8000/api`; when served from S3/CloudFront it calls the same-origin `/api`.

### Running the tests

```bash
cd backend
python -m unittest discover -s tests -t . -v
```

Tests run against an isolated SQLite database (no Postgres needed) — the `-t .` flag is required so the `tests` package initializer configures the test DB.

### Configuration & seed files

The global economic/negotiation settings now live in the database (tables `economic_config` and `negotiation_config`), editable from the Instructor tab. On first run they are **seeded** from these files, which remain the source of defaults:

- **`config/economic_params.json`**, **`config/negotiation_config.json`**, **`data/D_hist.csv`**
- **`data/demand_histories/*.csv`**: selectable demand scenarios (still file-based, copied per game)

## Current Project Status

### Implemented Features and Notes

- Complete game lifecycle (start, play, end)
- Contract negotiation with AI supplier
- Three contract types: buyback, revenue sharing, hybrid
- Conversational negotiation chat
- Round-by-round simulation with detailed profit breakdowns
- Demand generation (bootstrap and normal distribution methods)
- Configuration management (economic parameters, demand history, negotiation constraints)
- Phase-aware UI with clear guidance
- Game summaries with comprehensive statistics
- Negotiation history tracking
- AI provider fallback (works without AI configured; check ARCHITECTURE.md)
- **PostgreSQL persistence** for accounts, game sessions, rounds, and negotiations — games survive server restarts
- **Per-game settings snapshot**: economic and negotiation settings are captured when a game starts, so instructor edits never change a game already underway
- **Password-authenticated accounts** (name, student ID, section) with student/instructor roles; records are tied to real learners
- **Student-action logging**: structured logs plus a durable `event_logs` table
- Instructor CSV exports (participants, rounds, chat logs) generated from the database

See [HANDOFF.md](HANDOFF.md) for the data model and developer guide, and [DEPLOYMENT.md](DEPLOYMENT.md) for the VM/production setup.

### Future Work

- Prompt Engineering
- Multi-player or team-based gameplay
- Advanced analytics and visualization
- Additional contract types or mechanics
- Instructor dashboard with student progress tracking


## Contributing

This project is designed for educational use. For technical details about the codebase structure, API design, and data models, see [ARCHITECTURE.md](ARCHITECTURE.md).

**THIS FILE WAS GENERATED WITH AI, BUT REVIEWED**
