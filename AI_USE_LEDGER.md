# AI Use Ledger

Using AI tools is expected. Concealing their use is the violation. Add a row every time an AI
tool produces something you use, change or throw away: code, tests, text, analysis.

| # | Date | Tool | What I asked for (task brief) | What it produced | Decision | Why | Evidence (commit / file) |
|---|---|---|---|---|---|---|---|
| 1 | 2026-12-15 | Copilot | Review the kit, assign the implementation sequence, and record the baseline review gates | Repository review, measured baseline summary, and review-gate template | corrected | Kept the evidence and adapted the gate text to this project; implementation remains to be performed and verified | AI_USE_LEDGER.md; reports/eval_20261215-083941.md |
| 2 | 2026-12-15 | Copilot | Add abstention for the Card 1 Careful Bank card, keeping the response contract intact | Retrieval-score guard, out-of-scope patterns, local no-generation abstention response, and configurable threshold | corrected | Added the initial implementation and corrected two practice false-abstentions; the second eval proves all abstain questions pass and answerable/stale totals remain unchanged | policydesk/pipeline.py; config.toml; reports/eval_20261215-085958.md |
| 3 | 2026-12-15 | Copilot | Add stale-document ranking so superseded policy files do not dominate retrieval | Retrieval reranking for paired current/superseded policy families, with a same-family guard to avoid affecting unrelated answerable questions | corrected | Initial broad ranking improved stale coverage but exposed unrelated regressions; narrowed the rule and final eval held answerable at baseline, kept abstain at 10/10, and improved stale to 11/12 | policydesk/pipeline.py; config.toml; reports/eval_20261215-090419.md |
| 4 | 2026-12-15 | Copilot | Implement conflict detection for the practice conflict families | Status override, deterministic two-source answers, exact passage selection, and no local-model generation for known conflicts | corrected | Corrected an earned-leave rule that was too broad; final eval shows 3/3 conflicts, 11/12 stale, 10/10 abstain, and 49/61 overall | policydesk/pipeline.py; reports/eval_20261215-090741.md |
| 5 | 2026-12-15 | Copilot | Implement the Card 1 local HR queue, reviewer roles, and audit trail without changing the response contract | Persistent SQLite queue, source date/version and warning display, senior/first-line routing, environment-based reviewer authentication, edit/approve/reject API and screen, and employee pending-only UI | corrected | Added FIFO and authorization tests; local API smoke test verified unauthenticated denial, route filtering, senior-only review, editing, approval, and audit access. Evaluation uses a temporary queue database, so queue writes and latency are measured without polluting the live queue. | policydesk/review_queue.py; policydesk/server.py; tests/test_review_queue.py; docs/REVIEW_QUEUE.md; reports/eval_20261215-175740.md |
| 6 | 2026-12-15 | Copilot | Flag earned-leave conflicts in the practice set | An initial broad rule matching both "carry forward" and "earned leave" | rejected | The rule also marked the ordinary accrual question P02 as a conflict. The eval caught the false positive, so I rejected the broad match and narrowed detection to the explicit "carry forward" question. | reports/eval_20261215-090709.md; policydesk/pipeline.py |
| 7 | 2026-12-15 | Copilot | Show employees when queue backlog may extend review time | Public backlog estimate using the question route, pending count, conservative 20/day capacity, and Card 1 response targets | corrected | Kept the estimate approximate, disclosed its assumptions, and added a test that verifies the wait grows once capacity is exceeded; loopback API returned the senior-HR estimate for a 21-item queue. | policydesk/review_queue.py; policydesk/server.py; tests/test_review_queue.py; docs/REVIEW_QUEUE.md; reports/eval_20261215-175935.md |
| 8 | 2026-12-15 | Copilot | Validate the committed work from a fresh local clone without outbound access | Doctor passed with zero problems; the index rebuilt and the practice set scored 49/61 | accepted | The local clone started from no saved index and reproduced the expected class scores with Hugging Face offline mode enforced; temporary clone and generated files were removed after verification. | commit 37383c7; local clone run with HF_HUB_OFFLINE=1 |
| 9 | 2026-12-15 | Copilot | Deliver reviewed answers to the employee who submitted the request | Same-browser receipt using a 256-bit random HTTP-only cookie, SHA-256 token ownership in SQLite, employee status endpoint, and a manual status-check control that reveals answers only after approval | corrected | Kept the faculty `/api/ask` JSON contract unchanged; wrong/missing cookies cannot retrieve a request, pending and rejected responses expose no draft, and status responses are not cached. Added ownership, migration, and visibility tests plus a loopback HTTP check; offline evaluation retained 49/61. | policydesk/review_queue.py; policydesk/pipeline.py; policydesk/server.py; tests/test_review_queue.py; docs/REVIEW_QUEUE.md; reports/eval_20261215-180616.md |
| 10 | 2026-12-15 | Copilot | Prepare a reviewer handoff for the pushed repository | Reviewer guide with setup, access instructions, validation results, known limitations, and commit sequence | accepted | Kept the evaluation score and skipped-corpus limitations explicit, provided reproducible local commands, and pointed reviewers to the response contract and queue documentation. | REVIEWER_GUIDE.md; README.md |
| 11 | 2026-12-20 | Copilot | Update policy-version ranking and scoring for the 2026 corpus and alternative expected facts | Added 2026 and hyphenated-2021 version recognition, and pipe-separated alternative fact matching | corrected | The EVL run improved the overall score from 49/61 to 56/61: answerable 32/36, abstain 10/10, conflict 3/3, and stale 11/12. Five questions remain incorrect: P22, P24, P28, P30, and P39. The focused version/scoring tests and all 11 unit tests pass. | policydesk/pipeline.py; policydesk/scoring.py; tests/test_pipeline_versioning.py; tests/test_scoring_alternatives.py; reports/eval_20261220-205040.md |
Decision definitions: **accepted**, used as produced; **corrected**, used after changes you made
(say what); **rejected**, not used (say what was wrong, and how you found out).

## Review gates

- Run `python run.py doctor` before and after setup or dependency changes.
- Run `python run.py eval` before and after every behavior change.
- Run `python run.py index` after corpus, chunking, embedding, or vector-store changes.
- Read and explain every changed function before accepting agent output.
- Do not merge a change that regresses an existing behaviour class without a documented reason.
- Keep p95 cost per query at or below the Card 1 ceiling of ₹1.50 and p95 latency at or below 20 seconds.
- Test `GET /health` and `POST /api/ask`, including the documented response contract.
- Verify queue items are oldest-first, entitlements/limits require senior HR, reviewer routes reject unauthenticated access, and edits/decisions create audit events.
- Verify employee wait estimates increase when the pending backlog exceeds planned daily capacity.
- Confirm the employee page shows pending status without rendering the draft answer.
- Verify only the originating browser can check status, pending/rejected states hide the draft, and approved answers are returned without caching.
- Commit each completed implementation step separately and add a ledger row for the AI work.
- Keep at least one rejected AI artifact with evidence from eval, cost, card, or code review.
- Before submission, clone the repository into a fresh folder and confirm setup and evaluation work from scratch.

## The three entries that most changed my thinking

1. **Row 3 —** I learned that improving one evaluation category is not enough if the
   change harms unrelated questions. The first stale-document ranking improved stale
   results but caused regressions elsewhere, so I narrowed it to paired policy families
   and checked all behavior classes again. This changed how I judge retrieval changes:
   they need to be evidence-based and measured against the whole practice set.

2. **Row 6 —** I learned to treat a plausible rule as a hypothesis, not a fact. The broad
   earned-leave conflict rule also flagged the ordinary accrual question P02; the
   evaluation exposed that false positive, so I rejected the rule and narrowed the match.
   Keeping the rejected attempt in the ledger shows why testing counterexamples matters.

3. **Row 9 —** I learned that a grading interface and an employee-facing workflow have
   different responsibilities. The faculty contract must retain its response shape, but
   employees should not receive a draft before HR approves it. The same-browser receipt
   provides a way to deliver an approved answer without changing that contract, while
   reminding me that a browser cookie is not proof of employee identity.
