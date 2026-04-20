# CureForge App Setup (Current Boilerplate)

This document explains the current baseline in `app/`, what is already wired, what is still placeholder code, and how to safely bootstrap development before implementing higher-level cure-discovery tools.

## 1) What exists today

The `app/` directory is a thin scaffold for an agentic system built around LangChain and LangGraph. The implemented core is in `app/src/core/` and currently contains three active pieces: a provider factory, an OpenAI provider wrapper, and a base agent constructor that uses SQLite-backed memory. There is also one toy tool (`say_hello`) used to prove tool registration works.

Most other files are intentionally empty placeholders (`main.py`, service modules, prompt package files, tests, settings/logger utilities, and simulation script entry points). This is useful because it gives a clean structure, but it also means the project is not yet runnable end to end.

## 2) Directory intent

- `app/src/core/agent.py`: central factory for creating a compiled graph agent via `create_agent`.
- `app/src/core/providers/factory.py`: provider selector (`openai` only right now).
- `app/src/core/providers/openai.py`: OpenAI model client creation and API key validation.
- `app/src/core/tools/base_tools.py`: seed tool definitions with LangChain `@tool`.
- `app/simulations/inventory/0_template.json`: template payload for simulation inventory records.
- `app/src/services/`, `app/prompts/`, `app/simulations/scripts/`, `app/src/utils/`: reserved for upcoming business logic.

## 3) Dependencies and runtime

From the root `pyproject.toml`, required dependencies include:

- `langchain`
- `langchain-openai`
- `langgraph`
- `langgraph-checkpoint-sqlite`
- `python-dotenv`

Python requirement is `>=3.13`.

## 4) Environment and configuration prerequisites

At minimum, development requires:

- `OPENAI_API_KEY` in environment.
- A valid settings path for agent memory, either by implementing `get_settings()` in `app/src/utils/settings.py` with `DEFAULT_PATHS['agent_dbs']`, or by refactoring `agent.py` to accept an explicit memory path argument.

Without one of those two options, importing `create_base_agent()` will fail before runtime because `agent.py` currently calls `settings = get_settings()` at module import time.

## 5) Current hard blockers before feature work

- `app/src/utils/settings.py` is empty but required by `app/src/core/agent.py`.
- `app/main.py` is empty so there is no launch entrypoint.
- Logging utility is empty (`app/src/utils/logger.py`), so there is no standard telemetry path for tool calls and simulation outcomes.
- Tests are placeholders, so no safety net exists yet.

## 6) Suggested minimum bootstrap sequence

- Implement `get_settings()` and a small typed settings object, or refactor `create_base_agent()` to receive memory-path configuration explicitly.
- Create directories for memory DB output if absent.
- Add a smoke-runner in `app/main.py` that builds one agent and invokes one tool call.
- Add one smoke test that imports `create_base_agent` and validates provider setup behavior.

## 7) Why this matters for development

Reliable tool registration, deterministic configuration, and reproducible run logs are prerequisites for productive feature work. If this base setup remains partially empty, developers will lose time debugging import and path issues instead of building scientific workflows.

## 8) Running the Regulatory Readiness Dashboard (for IT / hosting)

The Regulatory Readiness Dashboard is a FastAPI web UI intended for non-technical regulatory users. They do **not** need Python or a terminal — a technical operator runs the server once and shares the URL.

### One-off local run

```bash
pip install -e .
python -m app.main
```

Then open `http://localhost:8000/` in a browser. The user drops in four JSON artifacts (discovery, retrospective, simulation, trial design), clicks **Run readiness check**, and gets the dashboard plus downloadable `report.json`, `dashboard.html`, and `MANIFEST.json`.

### Configuration (environment variables)

- `READINESS_RUNS_DIR` — where signed run snapshots are written. Default: `./runs`. Must be a persistent volume in production; snapshots are write-once and form the audit trail.
- `READINESS_HOST` — bind address. Default: `0.0.0.0`.
- `READINESS_PORT` — bind port. Default: `8000`.
- `OPENAI_API_KEY` — **optional**. Required only if users will tick the "Enable LLM advisory review" checkbox in the UI. The core deterministic readiness pipeline never touches this key.

### Providing the OpenAI API key (optional feature)

Three equivalent options, listed from easiest to strictest:

1. **`.env` file (recommended for local / dev).** Copy `.env.example` to `.env` in the same directory as `pyproject.toml`, set `OPENAI_API_KEY=sk-...`, and start the server with `python -m app.main`. The launcher auto-loads the file via `python-dotenv`. `.env` is gitignored.

2. **Shell export (recommended for ad-hoc runs).**

   ```bash
   export OPENAI_API_KEY=sk-...
   python -m app.main
   ```

3. **Production secrets manager.** Inject `OPENAI_API_KEY` as an environment variable at container / systemd / Kubernetes level (e.g. a Kubernetes `Secret` mounted as env, AWS Secrets Manager + `envFrom`, Docker `--env-file`). Never bake it into images or commit it.

If the key is missing at run time, the UI still works end-to-end; the advisory checkbox just returns a friendly 400 explaining the key is not configured, and unchecking it lets the user proceed normally.

### Production hosting

The ASGI application object is importable at `app.src.services.regulatory.web:app`, so it can be served by uvicorn or gunicorn directly without going through `app/main.py`:

```bash
uvicorn app.src.services.regulatory.web:app --host 0.0.0.0 --port 8000 --workers 4
```

Put the service behind an authenticating reverse proxy (nginx, Cloudflare Access, corporate SSO, etc.) — the app itself does not ship with auth because that is organisation-specific.

### Health check

`GET /health` returns `{"status": "ok"}` for readiness/liveness probes.

