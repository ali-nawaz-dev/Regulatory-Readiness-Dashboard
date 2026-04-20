# Mock scenario bundles

Each sub-folder contains a complete set of four JSON artifacts ready to
upload to the Regulatory Readiness Dashboard (one file per upload slot:
discovery, retrospective, simulation, trial_design). The scenarios are
designed to exercise different readiness profiles so a reviewer can see
how the dashboard reacts.

Upload order in the web UI is always the same:

- **Discovery artifact** → `discovery.json`
- **Retrospective observational artifact** → `retrospective.json`
- **Simulation / in-silico artifact** → `simulation.json`
- **Trial-design artifact** → `trial_design.json`

## 1. `oncology_green/` — Phase 3 PD-L1 inhibitor (NSCLC)

Fictional program **pembrolumab-next** for 1L PD-L1-high non-small-cell
lung cancer. All four artifacts are internally consistent: same endpoint
definitions, overlapping dose ranges, pre-specified analysis plan,
registered protocol, completed DSMB reviews, qualified QSP/MIDD models,
bias-diagnostic-audited real-world evidence.

Expected dashboard outcome:

- Overall readiness score: **high** (≥ 0.85)
- Blocking issues: **none**
- Major risks: **few or none**
- Contradictions: **none detected**
- Post-market plan: standard oncology surveillance signals

Use this as the "happy path" demo.

## 2. `cardio_amber/` — Phase 2b cardiovascular program (post-ACS MACE)

Fictional factor-Xa inhibitor **antixora** for secondary prevention
after acute coronary syndrome. Program has real problems but no hard
gate-failing ones:

- Discovery and the Phase 2b trial use a **3-component MACE** definition;
  the retrospective registry uses a **4-component MACE** definition
  (adds heart-failure hospitalization) → `endpoint_definition_mismatch`
  (medium severity).
- Preclinical simulation projects benefit at **25–50 mg** but the
  clinical dose range is **5–15 mg** → `dose_range_disagreement`
  (medium severity).
- Retrospective analysis lacks bias diagnostics and adjusts for only a
  subset of confounders → lowers real-world-evidence criterion score.
- Trial SAP was finalized **after** interim data review → lowers
  statistical-analysis criterion score.
- In-silico blocks are **not MIDD-qualified** → lowers MIDD criterion
  score.

Expected dashboard outcome:

- Overall readiness score: **moderate** (roughly 0.45–0.65)
- Blocking issues: **none** (no high-severity contradictions, observed
  human evidence exists, safety reviewed)
- Major risks: several (unqualified synthetic evidence, medium-severity
  contradictions)
- Contradictions: **2** (definition mismatch + dose disagreement)
- Deficiency report: concrete next experiments + regulatory questions

Use this to demonstrate contradiction detection and graded risk.

## 3. `rare_disease_red/` — Ultra-rare pediatric program (pre-IND)

Fictional enzyme replacement candidate **trixemasib** for Glycogen
Storage Disease Type Ib. Program is at pre-IND stage:

- **No observed-human evidence yet** — the "trial_design" slot carries
  a `retrospective_observational` tier because the proposed
  first-in-human study is still a draft protocol built on a natural-
  history registry.
- **No safety review**, no DSMB, no protocol registration.
- Preclinical model **not qualified**, pediatric PK is extrapolated from
  adult allometric scaling only, simulation uncertainty interval spans
  no effect.

Expected dashboard outcome:

- Overall readiness score: **0.0** (hard gates fire)
- Blocking issues: at least
  - `missing_observed_human_evidence`
  - `missing_safety_update`
- Major risks: unqualified synthetic evidence, etc.
- Contradictions: none (endpoints are different across tiers; this is a
  gap problem, not a conflict problem).
- Deficiency report: a long list of "before you can even file an IND"
  experiments.

Use this to demonstrate that the system blocks obviously under-prepared
programs rather than rubber-stamping them.
