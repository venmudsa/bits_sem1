# PolicyDesk Reviewer Guide

## Repository

- GitHub: <https://github.com/venmudsa/bits_sem1>
- Branch: `main`
- Reviewed implementation: `c8fe7b9` — `Complete ledger reflection entries`
- AI use and review gates: [AI_USE_LEDGER.md](./AI_USE_LEDGER.md)
- Full setup and project notes: [README.md](./README.md)

This guide and its README/ledger links are a documentation-only follow-up on `main`.

If the repository is private, the owner must invite the reviewer under **Settings →
Collaborators** with read access. If it is public, share the repository link.

## Project summary

PolicyDesk is a local policy-document assistant. It indexes the supplied DOCX, PDF, and
HTML corpus, retrieves policy passages, generates cited answers using a local Ollama model,
and records query cost and latency. It includes:

- Abstention for questions the corpus cannot support.
- Narrow stale-document ranking and explicit conflict surfacing.
- A local SQLite HR review queue with first-line and senior-HR routing, reviewer audit
  events, and source-version warnings.
- A same-browser receipt so an employee can check for an answer after HR approval.
- A practice evaluation that reports results by behavior class.

This is a course prototype, not a production HR service or identity system.

## Quick start (macOS/Linux)

From a fresh clone:

```bash
git clone https://github.com/venmudsa/bits_sem1.git
cd bits_sem1
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:1.5b  # only if the local model is not already installed
python run.py doctor
python run.py index
python run.py eval
python -m unittest discover -s tests
python run.py
```

The app runs at `http://127.0.0.1:8000`. See the README and the student setup guide in
`docs/` for Windows instructions and additional setup detail. First-time setup may need
network access to install packages and download the Ollama or embedding model. Evaluation
itself uses the local model; to prevent Hugging Face model downloads when the embedding
model is already cached, run:

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python run.py eval
```

## Reviewer workflow

- Employee interface: `http://127.0.0.1:8000`
- HR reviewer interface: `http://127.0.0.1:8000/review`
- Health check: `http://127.0.0.1:8000/health`
- Faculty response contract: [docs/RESPONSE_CONTRACT.md](./docs/RESPONSE_CONTRACT.md)
- Queue setup and limitations: [docs/REVIEW_QUEUE.md](./docs/REVIEW_QUEUE.md)

To try the reviewer interface, set separate first-line and senior-HR credentials in the
environment before starting the app. Follow the examples in `docs/REVIEW_QUEUE.md`; do not
put real passwords in this file, the ledger, or source code. The app defaults to loopback.
Do not expose it on a network as-is.

`POST /api/ask` remains the faculty grading/development interface and includes the draft
needed by the response contract. The employee page does not display that draft while
pending; it can retrieve the approved answer only from the browser that submitted the
request. The queue is local, and its cookie is not employee identity verification.

## Validation results

Recent validation used Hugging Face offline mode. The fresh clone was used for doctor,
indexing, and evaluation; unit and loopback checks ran from the matching local checkout:

- `python run.py doctor`: zero problems; the initial “no index yet” warning was expected.
- `python run.py index`: indexed 107 of 116 files into 242 chunks.
- `python run.py eval`: 49/61 overall (80%); answerable 25/36, abstain 10/10, conflict
  3/3, stale 11/12.
- Evaluation p95 cost: ₹0.0017; p95 latency: 339 ms.
- `python -m unittest discover -s tests`: 9 tests passed.
- Loopback checks covered cookie ownership, pending-answer secrecy, approval delivery, and
  no-cache status responses.

Known limitations: OCR is disabled, so scanned PDFs are skipped; unsupported PPTX files
are also skipped. The practice score is not perfect: 12 questions still fail, primarily
answerable cases. These limitations are recorded for review rather than hidden.

## Implementation commits

The milestones are separately committed on `main`:

1. `f9938ea` — Document baseline and AI review gates
2. `d870622` — Add retrieval-based abstention behavior
3. `8fce637` — Add stale-policy document ranking
4. `f253c18` — Add policy conflict detection
5. `6dd8277` — Add local HR review queue
6. `37383c7` — Show review backlog wait estimates
7. `6fe2b17` — Record fresh-clone validation
8. `b2b1f9d` — Add same-browser approved answer receipt
9. `c8fe7b9` — Complete ledger reflection entries
