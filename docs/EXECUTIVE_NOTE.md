# Executive Note — PolicyDesk

**Date:** 20 December 2026  
**Purpose:** Approval view for the PolicyDesk mini-project prototype  
**Status:** Functional local prototype; not production-ready

## Executive summary

PolicyDesk is an AI-assisted policy inquiry service that answers employees from the supplied HR, finance, IT, and general policy corpus, while identifying when it should abstain or escalate. The prototype adds narrowly tested safeguards for superseded documents and conflicting policies, plus a local HR review workflow.

The implementation has demonstrated measurable progress: the current practice evaluation reports **56/61 overall (92%)**, including **32/36 answerable questions**, **10/10 abstention questions**, and **3/3 conflict questions**, with stale-document handling at **11/12**. It also keeps response cost and latency below the stated Card 1 ceilings: **p95 cost ₹0.0016** against ₹1.50 and **p95 latency 330 ms** against 20 seconds.

The prototype is suitable for controlled review and further testing. It is not approved for production employee use because it lacks production identity, authentication, document governance, and enterprise deployment controls.

## Business value

### 1. Faster, evidence-based policy access

PolicyDesk converts natural-language employee questions into answers with source citations. This can reduce manual lookup effort and help employees use a consistent source of policy information.

### 2. Reduced risk of unsupported or outdated answers

The system abstains when the corpus does not support an answer and applies narrow rules to detect superseded policy families and conflicts. This is intended to reduce confident answers from the wrong policy version or a single side of a disagreement.

### 3. Controlled human review

A local review queue routes amount-, limit-, eligibility-, and entitlement-related items to senior HR and sends other items to first-line HR. Reviewers can edit, approve, or reject submissions; review actions are recorded in an audit trail.

### 4. Employee visibility

Employees receive an approximate review wait and can check whether their request is pending or has been approved. Approved answers are delivered only to the browser that submitted the request in the prototype.

### 5. Evidence-led delivery

The ledger shows that changes were accepted, corrected, or rejected based on evaluation and test evidence. The most important learning was not to optimize one behavior class at the expense of others: stale-document ranking was narrowed after a broader change caused unrelated regressions.

## Scope

### In scope

- Local indexing of supplied DOCX, PDF, and HTML policy documents.
- Retrieval of relevant policy passages and cited employee answers.
- Local-model answer generation through Ollama.
- Abstention for unsupported or intentionally out-of-scope questions.
- Stale-document ranking for paired superseded/current policy families.
- Conflict detection and simultaneous surfacing of conflicting policy facts.
- A fixed JSON response contract for faculty and development interfaces.
- Cost and latency logging for each query.
- Local SQLite queue for HR review.
- First-line and senior-HR route separation.
- Reviewer editing, approval, rejection, and audit events.
- Approximate backlog wait estimates.
- Same-browser status checks and approved-answer delivery for the prototype employee page.
- Practice evaluation, unit tests, loopback checks, and fresh-clone validation.

### Out of scope

- Enterprise employee identity management or HRIS integration.
- Production authentication, authorization, network security, or transport security.
- Automated publishing or delivery of approved answers to employees.
- Processing of unsupported document types such as PPTX and scanned PDFs when OCR is disabled.
- A guaranteed service-level commitment or real-time capacity forecast.
- Replacing HR legal or policy judgment.
- A complete or production-qualified policy corpus.
- Automated resolution of every policy ambiguity or document conflict.
- Continuous monitoring, incident management, backup, disaster recovery, or enterprise operations.
- Training or claims beyond the supplied practice and holdout evaluation.

## Success metrics

| Measure | Target / ceiling | Recorded practice result |
|---|---:|---:|
| Overall practice score | No target stated in the card/ledger | 56/61 (92%) |
| Answerable practice questions | Preserve the baseline | 32/36 (89%) |
| Abstention practice questions | 10/10 | 10/10 |
| Conflict practice questions | 3/3 | 3/3 |
| Stale practice questions | Improve the baseline | 11/12 |
| Unit tests | No regressions | 11 passed |
| p95 cost | ≤ ₹1.50/query | ₹0.0016/query |
| p95 latency | ≤ 20 seconds/query | 330 ms/query |

The overall score is not 100%. Five questions remain incorrect: P22, P24, P28, P30, and P39. These are primarily answerable citation or fact issues, with one stale-document fact issue. The result should therefore be treated as evidence of improved controlled prototype performance, not as proof of enterprise accuracy.

## Production implementation roadmap

The document identifies production limitations but does not provide an actionable implementation plan. The following phased roadmap converts the gaps into owned, time-bound work with measurable completion criteria.

| Phase | Scope | Owner | Timeline | Measurable completion criteria |
|---|---|---|---|---|
| 1. Identity and access foundation | Integrate employees and reviewers with enterprise employee authentication; implement role-based access control for employee, first-line HR, senior HR, policy owner, auditor, and administrator roles. | Identity & Access team, with HR Systems and application engineering | Weeks 1-4 | 100% of production accounts authenticate through the approved identity provider; MFA is enforced for reviewers and administrators; role tests deny all unauthorized actions; and terminated or transferred users lose access within the approved HR provisioning SLA. |
| 2. Policy lifecycle and audit controls | Define policy version management, document ownership and approval, superseded-document handling, audit event retention, and evidence export. | HR Policy Governance and Compliance, supported by application engineering | Weeks 3-7 | Every published document has an owner, effective date, review date, approval record and immutable version ID; retrieval excludes superseded versions unless explicitly authorized; audit events cover submissions, edits, approvals, rejections and exports; and the approved retention class is enforced. |
| 3. Data protection and escalation | Define data classification, encryption, secret management, logging redaction, backup and restore procedures, and escalation SLAs for first-line and senior HR. | Information Security and HR Operations | Weeks 6-9 | Sensitive fields are classified and encrypted in transit and at rest; secrets are not present in source or logs; backup restore is proven by a documented exercise; and escalation rules meet agreed targets, for example 95% of standard reviews escalated or resolved within 4 hours and senior reviews within 8 hours. |
| 4. Integration and deployment hardening | Add deployment security, environment segregation, infrastructure configuration, monitoring, health checks, incident procedures, release approvals and capacity testing. | Platform Engineering and SRE | Weeks 8-12 | No critical or high unresolved security findings; separate development, test and production environments are enforced; health and security monitoring generate alerts; the system passes load, rollback and backup-recovery tests; and release and incident runbooks are approved. |
| 5. Controlled production readiness | Complete end-to-end acceptance testing, operational handover, staff training and phased rollout with measured go/no-go gates. | Product Owner and Executive Sponsor | Weeks 12-16 | Practice and holdout thresholds remain met, with no critical findings from security, privacy or legal review; named administrators and on-call owners accept operations; 100% of pilot reviewers complete training; and pilot success is achieved before broader rollout. |

Each phase requires the named owner to record evidence in the release record before sign-off. Timelines are planning targets and may be revised only through documented change approval.

## Decisions and operating guardrails

1. Use the holdout and practice evaluations before changing retrieval or ranking behavior.
2. Run `python run.py doctor` and `python run.py eval` after setup or behavior changes.
3. Rebuild the index after corpus, chunking, embedding, or vector-store changes.
4. Keep the `/api/ask` JSON contract unchanged.
5. Do not merge behavior changes that regress an existing behavior class without a documented reason.
6. Keep p95 cost at or below ₹1.50 and p95 latency at or below 20 seconds.
7. Require senior-HR review for amount, limit, eligibility, and entitlement questions.
8. Keep pending and rejected answers hidden from the employee-facing status flow.
9. Preserve audit events for queue submissions, edits, approvals, and rejections.
10. Treat the review queue and same-browser cookie only as a local prototype, not identity verification.

## Recommended approval

Approve continuation of the prototype for demonstration, academic review, and controlled testing. Defer production deployment until named employee and reviewer identity, policy ownership, document lifecycle controls, audit retention, deployment security, escalation SLAs, and a documented acceptance threshold are added.

## Key evidence

- [AI use ledger](../AI_USE_LEDGER.md)
- [Current practice EVL report](../reports/eval_20261220-205040.md)
- [Reviewer guide](../REVIEWER_GUIDE.md)
- [Baseline and evaluation criteria](BASELINE_SCORES.md)
- [Response contract](RESPONSE_CONTRACT.md)
- [Review queue workflow and limitations](REVIEW_QUEUE.md)
- [Cost constraints](RATE_CARD.md)
