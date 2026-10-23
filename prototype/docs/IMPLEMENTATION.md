> 公开整理副本（2026-10-23，Codex）：保留原有结论、日期和署名；本机路径与私有材料链接已移除。历史的 PASS/NOT_RUN 仅适用于文中注明的构建和日期；不表示本次公开源码包已在新环境完成端到端复现。

# MVP v0.1 implementation record

2026-10-22 | Codex (exact model not independently verified)

User-authorized scope: new project only, project-local dependencies, temporary loopback
services and synthetic tests. No existing PTDS data, credentials, service changes,
external model, publication, OCR, devices or federated backend.

Approved goal: G2 local multi-person consent workflow, 24 synthetic people / 144
observations, two real execution domains, Keycloak + OPA + native PTDS.

Stage status at creation:
- P0: IN_PROGRESS
- P1-P5: NOT_RUN
- G3, OCR, live AI, medication: DEFERRED
- Real data / clinical validation / production ready: false

Authoritative requirements:
<ORIGINAL_LOCAL_PATH> by syncthing/obsidian sync/AI-obsidian/00_Inbox/AI/去中心化 AI 辅助真实世界研究网络——合成数据最小原型实施计划 v0.2.md

This file records implementation evidence, not authorization for any wider action.

## 2026-10-22 12:32 Asia/Shanghai | P0 accepted

- 114 pinned PTDS blobs remain unchanged; 32 Python wheels and 506 binary distribution files are hash-locked.
- Private Python 3.13.5; Keycloak 26.8.1 actually runs on the existing Temurin 21.0.8; OPA 1.21.3 evaluates and serves on loopback.
- 31 foundation tests pass (pytest and unittest are two runners for the same tests, not additive counts).
- Five actual listeners: 18800/18801/18802/18810/18811, all 127.0.0.1. All owned processes stopped after the probe.
- Minimal Windows glue fixes: explicit OS/PATHEXT, owned venv child-PID verification, Narayana built-in MBeanProcessId instead of SocketProcessId. Upstream packages are not patched; transaction recovery is not disabled.
- Initial proof snapshot: artifacts/p0-initial-accepted/. One test-client deprecation warning remains; no component upgrade was made.
- P1 begins next. Real PTDS observations, OIDC login, ResearchGrant, study computation, UI and G2 are not yet accepted.

## 2026-10-22 | P1 native-data gate accepted

- Receipt: artifacts/p1-receipt.json; run SYN-G1-c313b61e472e. Thirteen actual tests passed.
- All 24 separate PTDS instances contain six native observations (144 total). CSV bytes, native revisions and availability references are preserved.
- Two real node processes imported/read the fixtures. After stopping and restarting all three P1 services, every retry retained six observations and the original AS_KNOWN digest.
- Native Windows lock also serializes adapter initialization; this fixes an observed concurrent first-import race without patching upstream.
- P1 private lab endpoints require rotating per-process credentials, reject browser origins, cross-domain nodes, arbitrary paths and oversized/invalid JSON; use native input_guard body handling.
- Services stopped. This is the MVP P1/G1 data milestone, NOT research authorization acceptance: trusted fixture validation can inspect synthetic views; P2 must replace that boundary before any researcher workflow.
- P2 begins next; P3-P5 and G2 remain NOT_RUN. OCR, G3, real AI and clinical validation remain untested.

## 2026-10-22 12:59 Asia/Shanghai | P2 authority gate accepted

- Receipt: artifacts/p2-initial-accepted/p2-receipt.json; run SYN-P2-bc9c744309. Fifteen unit tests, seven actual OPA policy tests and 25 integration checks passed (separate categories, not a single invented test count).
- Nine real independent Edge/Playwright login contexts exercised Keycloak 26.8.1 and Authlib 1.9.1; nodes independently introspect forwarded access tokens. Roles alone do not allow reading arbitrary studies or nodes.
- Six owners imported their own synthetic CSV through the same authenticated business endpoint used by later UI. P1 separately verified all 24/144 observations.
- Real OPA automatic grant, manual approval, optional refusal reason, no response, counterproposal/new confirmed version/new consent, local revocation and idempotency passed. Old resource terms do not automatically cover a new version.
- Each node's append-only research.sqlite is the RG authority. The coordinator stores references, not authoritative grant JSON. Disabling preauthorization leaves already-issued grants governed by their own states.
- Actual OPA shutdown blocked new approval. All project processes stopped. Expiry-at-the-exact-boundary is a labeled injected-clock unit test, not a claim that a live hour elapsed.
- Local revocation is real; release_barrier=PENDING remains explicit because P3 is not implemented yet. No execution or delivery acceptance is claimed by P2.
- Browser plugin unavailable: used locked Playwright 1.54.0 with installed Edge 155.0.4283.62. Windows sandbox denied its named-pipe creation; the exact synthetic acceptance script subsequently ran with approved scoped escalation.
- Earlier HTTP-only form harness failed because it did not send Keycloak's Secure cookies over HTTP. Genuine Edge loopback contexts succeeded without relaxing identity settings. Historical failed receipts remain in their runtime folders.
- Keycloak realm import requires <realm>-realm.json. Fixed the generator, not upstream. Keycloak full-scope and Authlib/httpx deprecation warnings remain documented; no version switch occurred.
- P3 begins next. G2, production security, real AI, OCR, G3 and medical validity are NOT accepted.

## 2026-10-22 13:34 Asia/Shanghai | P3 local gate accepted

- `artifacts/p3-receipt.json` joins two actual, separately isolated runs with deterministic component tests. Each source receipt retains its own code digest; the gate script and two added fault assertions changed the aggregate project digest after the two runtime checks. Final P5 must recheck the final combination.
- `SYN-P3-before-98ec8ef4`: 24 actual owner sessions, 144 native observations, two distinct actual execution PIDs, 12 authorized people; exact subject sum 1462.0 and mean 731/6. Post-commit revoke preserves the historical delivery and retry ID.
- `SYN-P3-after-d71886c2`: separate realm and audience identity; F revokes first, A/C explicitly authorize a new protocol version, eight subjects, sum 548.0 and mean 68.5. No research reads for B/D/E/F in this run.
- I-09 prepares actual native AS_KNOWN views and returns opaque process-local handles; I-10 returns an attempt receipt; I-11 authenticates actual worker submissions into coordinator quarantine. No observation rows travel through these public projections.
- Fixed algorithm rejects small domain cells, incomplete/unknown values, duplicate/conflicting contributions, extra output fields, stdout/stderr, logging and exception detail channels. The registered code and host remain trusted; this is not an arbitrary-code sandbox.
- Component faults explicitly use controlled clocks, hooks or authority doubles for expiry, mid-computation revoke, timeout, UNKNOWN_STOP and barrier/commit races. They are not misrepresented as all being live service fault tests.
- Live components use connection reuse, not authorization-result caching. Keycloak introspection and OPA checks remain online at protected boundaries.
- Both actual runs stopped all five services. P4 now begins; G2 is still NOT_RUN.

## 2026-10-22 13:42 Asia/Shanghai | P4 visible interaction gate accepted

- `artifacts/p4-receipt.json`, run `SYN-P4-ui-4e6a25dc`: actual visible buttons in 28 independent browser login contexts. Twenty-four owners import their own six native observations; A automatic grants, B counterproposals, C/F manual approval, D refusal and E no response remain distinct.
- Five Chinese sections work with the same business APIs used by automation. Data owners also carry RESEARCHER role, but per-study/per-node authorization remains separate. No admin-all-read path was added.
- Fixed AI draft preserves the question and stays unconfirmed until an explicit click. Unsupported causal/factor templates are rejected. No live model or data-to-model path exists.
- Actual resource acceptance, two-domain computation, designated review, prepare/commit, browser receipt and acknowledgement, then owner revoke passed without direct database edits.
- Browser/IAB absent; used locked Playwright with installed Edge. The first UI harness failed at its evaluation-based wait under CSP; changed the harness to locator assertions, not application CSP. The failed run and stopped-process receipt remain preserved.
- Main agent visually inspected questions-desktop, task-release-desktop and received-mobile screenshots: correct five labels, white/gray/blue text-oriented layout, readable Chinese typography, explicit synthetic/fixture labels, distinct action/state controls and no horizontal overflow. Exact long Decimal values wrap on mobile; a concise display with exact payload retained is a planned final polish.
- All five owned services stopped. P5 starts now; G2 remains NOT_RUN until final combination and traceability checks finish.

## 2026-10-22 | Final-review correction before delivery

- The first final-regression build passed P0–P3 but was deliberately stopped during its P4 rerun after review found a real lifecycle gap: preparation reads were absent from stop-state accounting. The prior gate coverage was insufficient for this interleaving; no G2 success was delivered.
- Two new failure assertions reproduced the premature STOPPED result. The domain now records PREPARING in its private append-only ledger before the first view read, with PID/creation identity; preparation and computation both contribute to UNKNOWN_STOP. READY/QUARANTINED preparation is recorded only when preparation ends.
- Both preparation assertions plus existing executor/fault tests passed after the fix (15 tests in that targeted run). This is a deterministic native-storage component regression, not an invented live withdrawal timing measurement.
- Added a visible cancel action for quarantined tasks and explicit permit renewal on prepare. Renewal retains release/task/result identity while obtaining new single-use permits. The final browser run checks the stable release ID and advancing prepare revision.
- Long Decimal values now use an explicitly abbreviated display with the complete exact payload available in details and the actual received JSON. Statistical calculation/serialization and tolerance did not change.
- New frozen build: `38a1ebb36e73a8fd846636803538b6934a654b3d9733d1507265f8cd9d48ce53`. A complete new final regression is required; the old interrupted result is not reused.

## 2026-10-22 14:10 Asia/Shanghai | P5 / G2 final acceptance

Recorded by Codex (exact runtime model not independently verified).

- Full final regression completed at 2026-10-22T06:07:23Z: `artifacts/mvp-receipt.json` reports P0–P5 PASS / G2 PASS, with all stage proofs bound to build `38a1ebb36e73a8fd846636803538b6934a654b3d9733d1507265f8cd9d48ce53`.
- 97 tests and 36 subtests passed; actual OPA policy runner passed 7/7. Two dependency deprecation warnings remain. T: 39 PASS / 1 NOT_RUN; WIN: 12 PASS / 6 NOT_RUN; ENV: 6 PASS / 2 NOT_RUN. These are distinct verification categories, not additive independent tests.
- Fresh before/after runtime spaces `SYN-P3-before-d4334f82` and `SYN-P3-after-ce8bc4db` each imported 24/144 native records, used two actual execution processes, validated independently expected answers, stopped/restarted, and retained native records, revocation, committed delivery and acknowledgements. Audience identities differ. Actual identity/node outages fail closed.
- Final Chinese UI run `SYN-P4-ui-69180ffb` passed 45 browser checks in independent login contexts; all mutations used public business APIs via visible controls. Both desktop 1280×800 and mobile 390×844 passed overflow checks. Main agent opened all four final screenshots and visually checked Chinese text, five navigation groups, AI-fixture labeling, quarantine/review actions and received-result display.
- Exact numeric payload remains in expandable details and received JSON; the shorter on-screen Decimal is explicitly marked abbreviated. No screenshot contains synthetic passwords or tokens.
- All stage stop receipts report all owned services STOPPED. Independent TCP listener inspection at 14:08 found no listeners on 18800/18801/18802/18810/18811. An additional CIM-wide process scan was denied by Windows; it is not counted as a successful zero-process check.
- Sampled peak sum RSS: 4280.82 MiB; end-of-run D: free space: 9.113 GiB. Shared memory may be double-counted and disk free is volume-wide. Historical runs are retained; no destructive cleanup performed.
- Final scope remains Windows/local/synthetic/fixed-AI only. G3, live AI, OCR and clinical validity are NOT accepted. Existing PTDS data/services and Obsidian were not modified; no Git commit or publication was performed.
- Human-readable handoff: `docs/ACCEPTANCE-v0.1.md`; user and developer entrypoints: README and `docs/USER-AND-DEVELOPER-GUIDE.md`.

