# Core Quality and Team Trial Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans. Work continuously within the user's explicit approval; do not repeat approval gates for this scope.

**Goal:** Improve the existing program first, produce two understandable Word reports from verified results, then prepare the UI and five-person browser trial.

**Architecture:** Keep frozen source/analysis/route history compatible. Add deterministic quality/readiness projections, source reliability and a shared backend model protection layer; integrate and evaluate before documentation and UI work.

**Tech Stack:** Existing Python/FastAPI/Pydantic/httpx, standard sqlite3/asyncio as needed, native ES modules/DOM/IndexedDB, pytest/Playwright/Node, bundled document runtime.

**Spec:** docs/superpowers/specs/2026-10-25-core-quality-and-team-design.md

## Global Constraints

- New real-model allowance: Flash only, at most6 requests,2CNY, no automatic retries, root-only provider access; old ledgers immutable.
- Preserve user change to paired-semantic-brief-2026-10-23.md and untracked output/PDF. No keys/private text/weights/headers committed.
- Sources and all conditions retained; no relaxed quote matching, invented semantic accuracy, or silent model-response repair.
- Main order: core code and validation → two plain-language reports → UI/team trial. Independent projects/JSON exchange; Windows and Mac clients.

## Review Focus

- Imported legacy1.0 snapshots must not fail solely because new projections exist; derived1.1 quality must be recomputed.
- Missing-information rules and numeric hints cannot be portrayed as semantic verification or falsify original text.
- Budget reservation/unknown use/cancel/restart/concurrent requests must not overspend or retry.
- Cached source timestamps and metadata must distinguish actual acquisition from reuse; credentials never enter errors/exports.
- Five-client load and in-flight cancellation must not produce concurrent GPU execution or lose original candidate/project data.

### Task1: Evidence quality and readiness (agent A)

Files: app/technical_analysis.py, app/technical_routes.py, app/static/technical-workspace*.mjs, technical-brief.mjs, new technical-quality.mjs, focused tests.

- [x] Write/observe failing tests for known missing-information limitation, partial compound citation, mandatory status counts, legacy brief and tampered projection.
- [x] Implement pure derived quality/readiness projection and atomic/scope-aware prompts, new brief1.1 with legacy1.0 support.
- [x] Verify unchanged fullcondition/quote/hash checks and precise model-vs-program labels in UI/HTML/JSON.

### Task2: Retrieval reliability (agent B)

Files: app/openalex.py, app/paper_workflow.py or focused new provider helper, bge_service/main.py, focused tests. Root owns main/config integration.

- [x] Read official primary docs; add credential-safe provider configuration, explicit outage/no-results status; bounded cache only with truthful acquisition metadata.
- [x] Add bounded BGE wait/queue, preserve one-running-inference and cancellation semantics.
- [x] RED/GREEN timeout/429/cache-age/credential-leak/concurrency cases; report interfaces and actual tests.

### Task3: Runtime model protection (agent C)

Files: new app/runtime_model_protection.py, app/config.py and focused tests; root integrates app/main.py.

- [x] RED tests durable reserve/unknown/limit/restart/duplicate/concurrency and no sensitive ledger content.
- [x] Implement shared transport/runtime factory for all paid routes, metadata-only state, normal load_settings enabled/default2CNYdaily+concurrency1; Settings direct mock opt-out.
- [x] Export stable factory/status/lifespan interfaces to root and mock verify; no actual calls or keys.

### Task4: Integration and bounded real evaluation (root)

- [x] Integrate C into create_app, B configuration/status, A front/back contracts; avoid overlapping edits.
- [x] Independent task/whole-branch review; fix concrete issues with regressions.
- [x] Same public-source comparison with fresh at-most6/2CNY ledger, no retries; record format/citation/interpretation/incomplete and timings/cost separately.
- [x] Appropriate full offline regression and actual browser/restore test; summarize research limits, update D052/hand-off/sources.

### Task5: Two readable reports (root afterTask4)

- [x] Read documents skill, locate runtime; prepare first report about basics/program/research design/evidence and second about project narrative/method series/claims for proposal writers.
- [x] Create separate DOCX, render/visually inspect, retain editable sources and evidence links; verify all numerical claims against current artifacts.

### Task6: UI and five-person trial (root afterTask5)

- [x] Keep existing independent-project state; add project selection/creation/overwrite safety with rollback and no-model restore tests.
- [x] Reorganize workflow UI/states/queue/cost messages, preserve folds/quotes/legacy functions, desktop narrow checks.
- [x] Prepare access-controlled hosting/startup/check artifacts and Windows/Mac browser instructions. Resolve actual reachability from available personal machines; no invented hosting result or unauthorized service purchase.
- [x] Update reports if secondary-stage implementation materially changes their described capabilities; final independent review and local commits.

Completion ruling: Userhasnoserver/domain andexplicitlyrequesteddeploymentpackageonly. Sourcebundleandconfigurationcomplete; actualDocker/GPU/TLS/remoteacceptanceunperformedasdocumented. Optionalpagecachedeferredtruthfully(cache_status:not_used). Fullresult1186Pythonpassed/1Windows-symlinkskip;202JS;realcase5/6calls0.201358CNY.
