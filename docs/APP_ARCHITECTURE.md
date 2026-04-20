# App Architecture Map (app/)

This is a practical architecture map for developers who will implement tool-driven cure-discovery workflows.

## Core execution path today

1. `create_base_agent()` in `app/src/core/agent.py` receives id, provider, model, tools, and system prompt.
2. `get_provider()` in `app/src/core/providers/factory.py` selects provider implementation.
3. `get_openai_provider()` in `app/src/core/providers/openai.py` validates `OPENAI_API_KEY` and returns `ChatOpenAI`.
4. `SqliteSaver` is currently configured with `agent_{id}_memory.db` under `settings.DEFAULT_PATHS['agent_dbs']` (via `get_settings()` imported in `agent.py`).
5. `create_agent()` compiles the graph with model, tool list, prompt, and memory.

## Tool architecture today

Only one test tool exists in `app/src/core/tools/base_tools.py`:

- `say_hello() -> str`

This confirms the wiring pattern to follow for all future structured scientific tools:

- define typed input/output
- decorate with `@tool`
- pass tool list into `create_base_agent()`

## Simulation side today

`app/simulations/inventory/0_template.json` currently defines a generic inventory schema:

- `id`
- `name`
- `description`
- `dataset_id`
- `kwargs`

This can evolve into run manifests, trial scenarios, synthetic cohorts, and retrospective replay configurations.

## What is intentionally missing

- No orchestration state machine for multi-step cure-discovery loops
- No scientific data adapters (papers, trial registries, EHR-like tables)
- No evidence-grading engine
- No retrospective bias diagnostics
- No digital-twin simulation orchestrator
- No regulatory dossier generator

## Design implications for the next phase

Developers should treat the current scaffold as a clean spine and avoid overfitting to temporary hacks. The long-term design target is a modular toolchain where each scientific step in the execution loop is represented by a deterministic tool contract that can be audited, replayed, and evaluated.
