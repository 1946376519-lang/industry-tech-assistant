# Restricted team deployment package

**Goal:** Prepare, without deploying, a source-only Linux NVIDIA GPU server package for five browser users.

**Approved scope:** Own `deploy/` and `tests/test_deployment_package.py`; no provider requests, credentials, installation, infrastructure purchase, deployment, or changes to application/settings/log files.

**Design:** Caddy is the sole published service and authenticates every application path over HTTPS. The single-worker app owns one durable daily budget ledger. BGE binds loopback in the app container's network namespace, uses one worker, and mounts the existing fixed-revision weights read-only. The app retains outbound access for its existing upstream services. Five hashed credentials live in a private directory outside the checkout. Project data remains in each user's browser/export workflow.

**Ruling:** Use `network_mode: service:app` for BGE because the existing client deliberately permits only loopback; accepting a new hostname would weaken that boundary and require an unrelated app change.

**Ruling:** Use Caddy's official image and unbuffered proxy mode, with proxy retries disabled. No server/domain currently exists, so templates must fail until an administrator supplies real TLS and five credentials. GPU/container/network suitability remains an operator acceptance step.

## Implementation and evidence

- [x] Write failing tests for source-only archive inclusion, exclusion, symlink refusal, manifest integrity, private-config validation, and service exposure/single-worker contracts.
- [x] Add allowlist builder and manifest verification; never copy a checkout recursively.
- [x] Add Compose, Dockerfiles, build-context allowlists, pinned direct dependencies, Caddy configuration and empty credential templates.
- [x] Add private-config preflight and operator/browser handoff, including zero-paid acceptance checks and explicit untested deployment boundaries.
- [x] Run focused local checks; hand root the exact build command after the UI is ready. Root owns integration regression and deployment approval.

**Local evidence:** Initial package test failed because the builder did not exist; a later export-module inclusion check failed and was corrected. A real Uvicorn middleware/ASGI test reproduced an HTTP canonicalization redirect behind HTTPS; the private proxy-header configuration fixes that behavior. Independent targeted review found no Important/Critical issues. Docker/GPU/TLS/server permission and external acceptance remain unperformed. Windows prevents creating the symlink fixture, so that case is explicitly skipped.

## Review focus

Check secret-like extra files, symlinked runtime files, altered ZIP members, duplicate or missing credentials, public backend ports, multiple worker/replica settings, ledger volume loss, Docker interpolation of bcrypt dollar signs, incorrect TLS origins, and NDJSON buffering. No generated model bill is a platform invoice; five users share one daily 2 CNY guard.
