# Regulatory Evidence Packager and Readiness Auditor

Final-stage toolchain that compiles discovery, retrospective, simulation, and
trial-design outputs into a structured evidence package with a readiness
score, explicit deficiencies, next-step recommendations, and a signed,
immutable run snapshot.

Built for [TASK5](../TASK5.md).

---

## What it does

Given four upstream JSON artifacts, the system:

1. **Assembles** an evidence bundle, validating provenance on every block
   (`source_tool`, `run_id`, `version`, `timestamp`, `confidence_level`).
2. **Classifies** each block into one of three tiers — *observed human*,
   *retrospective observational*, *in-silico / synthetic* — and surfaces
   them separately in the report.
3. **Detects contradictions** across blocks with rule-based detectors
   (e.g. opposing effect directions on the same endpoint, endpoint
   definition mismatches, unqualified synthetic claims).
4. **Scores readiness** deterministically with transparent weighted
   criteria and hard regulatory gates; same input always yields the
   same score.
5. **Drafts a deficiency report** with recommended next experiments and
   regulatory engagement questions.
6. **Drafts a post-market monitoring plan** (signals, data sources,
   cadence, escalation thresholds).
7. **Signs and snapshots** the full run: canonical JSON report,
   standalone HTML dashboard, source artifacts, all hashed into a
   `MANIFEST.json` with a Merkle-style root. Files are written read-only.
8. **(Optional)** Runs an **LLM advisory review** of endpoint rationale
   strength. The advisory sits *outside* the canonical report to
   preserve deterministic reproducibility — see
   [AI boundaries](#ai-boundaries) below.

---

## Quickstart

### Prerequisites

- Python 3.13+

### Install

```bash
cd codebase
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

### Run the web UI

```bash
python -m app.main
```

Open <http://localhost:8000/>, upload the four JSON artifacts, hit
**Run readiness check**, and the dashboard plus downloads (`report.json`,
`dashboard.html`, `MANIFEST.json`) are served immediately.

Try the bundled mock scenarios under
`app/simulations/datasets/mock_scenarios/` to see green / amber / red
readiness paths.

### Run the tests

```bash
pytest
```

67 tests covering schemas, provenance, contradictions, scoring
reproducibility, dashboard output, signed snapshots, policy overrides,
the advisory LLM layer, and HTTP integration.

### Optional: enable the LLM advisory

Copy the template and set your key:

```bash
cp .env.example .env
# edit .env → OPENAI_API_KEY=sk-...
python -m app.main
```

Then tick **Enable LLM advisory review** on the upload form. Without a
key the core pipeline still runs normally; the advisory just isn't
produced. See [`docs/APP_SETUP.md`](docs/APP_SETUP.md) for production
hosting and secrets guidance.

---

## Architecture

```
           upstream JSON artifacts (discovery, retrospective,
                    simulation, trial_design)
                              |
                              v
                     +---------------+
                     |   assembler   |  ── validates provenance,
                     +---------------+     tiers every block
                              |
               +--------------+--------------+
               v              v              v
       +---------------+ +---------+ +---------------+
       | consistency   | | scoring | | postmarket    |
       | (rule-based)  | |         | | plan draft    |
       +---------------+ +---------+ +---------------+
               |              |              |
               +----- deficiency.py ---------+
                              |
                              v
                     +---------------+     +---------------------+
                     |    report     |     |  advisory (optional |
                     |   (canonical) |     |   LLM, NOT canonical)|
                     +---------------+     +---------------------+
                              |                     |
                              +----- snapshot ------+
                                     (signs both,
                                  Merkle MANIFEST.json)
```

All arrows between assembler and snapshot are **pure Python with zero
LLM calls**. That is what guarantees reproducibility.

---

## TASK5 compliance map

| TASK5 requirement                          | Implementation                                                                          |
| ------------------------------------------ | --------------------------------------------------------------------------------------- |
| Evidence bundle assembler                  | [`app/src/services/regulatory/assembler.py`](app/src/services/regulatory/assembler.py)  |
| Consistency / contradiction checker        | [`consistency.py`](app/src/services/regulatory/consistency.py)                          |
| Readiness scorer (weighted + hard gates)   | [`scoring.py`](app/src/services/regulatory/scoring.py)                                  |
| Deficiency report generator                | [`deficiency.py`](app/src/services/regulatory/deficiency.py)                            |
| Post-market monitoring plan                | [`postmarket.py`](app/src/services/regulatory/postmarket.py)                            |
| Required provenance on every block         | [`schemas.py:Provenance`](app/src/services/regulatory/schemas.py)                       |
| Canonical `readiness_report` schema        | [`schemas.py:ReadinessReport`](app/src/services/regulatory/schemas.py)                  |
| Tier separation (human / retro / in-silico)| [`schemas.py:EvidenceTier`](app/src/services/regulatory/schemas.py)                     |
| Test: missing-provenance rejection         | [`tests/.../test_provenance.py`](app/tests/services/regulatory/test_provenance.py)      |
| Test: contradiction detection              | [`tests/.../test_contradictions.py`](app/tests/services/regulatory/test_contradictions.py) |
| Test: readiness score reproducibility      | [`tests/.../test_reproducibility.py`](app/tests/services/regulatory/test_reproducibility.py) |
| Example end-to-end readiness report        | [`mock_evidence/readiness_report.example.json`](app/simulations/datasets/mock_evidence/readiness_report.example.json) |

### Bonus points delivered

| Bonus                                  | Where                                                    |
| -------------------------------------- | -------------------------------------------------------- |
| Signed artifact manifest (SHA-256 + Merkle root) | [`snapshot.py`](app/src/services/regulatory/snapshot.py) |
| Immutable run snapshots (chmod read-only) | [`snapshot.py`](app/src/services/regulatory/snapshot.py) |
| Machine-readable policy file for thresholds | [`policy.py`](app/src/services/regulatory/policy.py), [`policy.json`](app/src/services/regulatory/policy.json) |
| Static HTML dashboard (POC)            | [`dashboard.py`](app/src/services/regulatory/dashboard.py) |
| Non-technical web UI                   | [`web.py`](app/src/services/regulatory/web.py)           |
| Optional LLM advisory layer (audited, opt-in) | [`advisory.py`](app/src/services/regulatory/advisory.py) |

---

## AI boundaries

Reproducibility is a hard requirement in TASK5. Every function in the
core pipeline (assembler → consistency → scoring → deficiency →
postmarket → report) is a pure deterministic Python function with no
LLM calls and no network I/O. The same input always produces the same
canonical JSON and the same SHA-256.

An optional **LLM advisory layer** ([`advisory.py`](app/src/services/regulatory/advisory.py))
provides something the rules cannot: a semantic judgment of whether an
endpoint's rationale is strong / moderate / weak. To preserve the
reproducibility guarantee, this layer is strictly separated:

- Its output is an `AdvisoryReview`, a **different** artifact from
  `ReadinessReport`. No scoring or gating function consumes it.
- It is **opt-in** via a checkbox in the UI and requires
  `OPENAI_API_KEY`. Missing key → graceful skip, not a crash.
- Full provenance (`model`, `temperature=0`, `prompt_sha256`,
  `timestamp`, `status`) is recorded and the advisory file is hashed
  into the same `MANIFEST.json` as the canonical report.
- In the dashboard it renders in its own section with a yellow
  "AI-generated advisory — not part of the canonical readiness report,
  not used in scoring or gating" banner.
- The invariance is tested:
  [`test_advisory.py::test_readiness_report_canonical_json_is_unchanged_by_advisory`](app/tests/services/regulatory/test_advisory.py).

---

## Layout

```
codebase/
├── app/
│   ├── main.py                         # Uvicorn launcher (loads .env)
│   ├── src/services/regulatory/        # Core toolchain + web UI
│   │   ├── assembler.py  consistency.py  scoring.py
│   │   ├── deficiency.py postmarket.py   report.py
│   │   ├── snapshot.py   dashboard.py    policy.py
│   │   ├── advisory.py                  # Optional LLM layer
│   │   ├── schemas.py    errors.py
│   │   ├── policy.json                  # Default thresholds
│   │   └── web.py                       # FastAPI UI
│   ├── simulations/datasets/
│   │   ├── mock_evidence/               # Minimal fixtures + example output
│   │   └── mock_scenarios/              # Green / amber / red end-to-end bundles
│   └── tests/services/regulatory/       # 67 tests
├── docs/
│   └── APP_SETUP.md                     # Hosting, env vars, secrets
├── .env.example                         # Copy to .env for OPENAI_API_KEY
├── .gitignore
└── pyproject.toml
```

---

## Determinism & audit guarantees

- **Canonical JSON**: `canonical_json(report)` emits sorted keys and
  `ensure_ascii=False` UTF-8. Re-hashable, diff-friendly.
- **Merkle-style manifest**: every file in a run snapshot has a SHA-256
  in `MANIFEST.json`; the root is the SHA-256 of the sorted file
  digests. `verify_snapshot(path)` recomputes the whole tree.
- **Write-once snapshots**: `sign_and_snapshot` refuses to overwrite an
  existing `run_id` and `chmod`s every file read-only on creation.
- **Policy as data**: scoring weights, minimum coverage, and hard gates
  live in [`policy.json`](app/src/services/regulatory/policy.json)
  and can be replaced per-run via a form upload without code changes.

---

## API surface

The regulatory package re-exports everything needed for end-to-end use:

```python
from app.src.services.regulatory import (
    assemble_evidence_bundle,
    check_contradictions,
    score_readiness,
    generate_deficiency_report,
    draft_postmarket_plan,
    build_readiness_report,
    canonical_json,
    sign_and_snapshot, verify_snapshot,
    render_dashboard,
    review_endpoint_rationale,           # Optional LLM layer
    Policy, load_policy,
    ReadinessReport, AdvisoryReview,
    # ...
)
```

See [`app/src/services/regulatory/__init__.py`](app/src/services/regulatory/__init__.py)
for the full public API and [`docs/APP_SETUP.md`](docs/APP_SETUP.md) for
deployment details.
