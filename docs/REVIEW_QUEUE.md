# HR review queue

PolicyDesk stores every live question in a local SQLite review queue at
`logs/review_queue.sqlite3`. Evaluation uses a temporary queue database that is removed
afterward, so practice questions do not enter the live queue.

## Configure reviewer access

Set credentials in the environment before starting the app. Do not put passwords in
`config.toml`, source files, or the AI use ledger.

macOS/Linux:

```bash
export POLICYDESK_FIRST_LINE_USER="first-line-reviewer"
export POLICYDESK_FIRST_LINE_PASSWORD="use-a-private-password"
export POLICYDESK_SENIOR_HR_USER="senior-hr-reviewer"
export POLICYDESK_SENIOR_HR_PASSWORD="use-a-different-private-password"
python run.py
```

In PowerShell, use `$env:POLICYDESK_FIRST_LINE_USER="first-line-reviewer"` (and similarly
for the other three variables) before starting PolicyDesk.

If either role is not configured, review routes return HTTP 503 rather than allowing
unauthenticated access. Credentials are checked with HTTP Basic authentication. The app
defaults to `127.0.0.1`; do not expose this prototype on a network without adding
transport security and production authentication.

## Review workflow

- Open `http://127.0.0.1:8000/review` and authenticate as a reviewer.
- Items are listed oldest first. Questions about amounts, limits, eligibility, or
  entitlements are routed to `senior_hr`; other questions go to `first_line`.
- First-line reviewers can edit, approve, or reject first-line items.
- Senior HR reviewers can review both queues and are required for senior-HR items.
- Rejections require a reason. Edits remain pending until a reviewer approves or rejects.
- Submissions and every reviewer edit/decision are recorded in the SQLite audit table.
- The reviewer screen displays a source date/version when one is found in the cited passage
  or filename. Undated and potentially superseded sources receive a "Check version" warning;
  conflicting items show a conflict warning.
- Employee responses include the current pending count and an approximate wait. The estimate
  uses a conservative 20-question/day capacity and the memo's 4-hour location / 1-working-day
  entitlement targets; it is an operational estimate, not a guarantee.
- While review is pending, the employee page does not display the draft. It displays the
  approved answer only after the employee checks status from the same browser.
- Each browser receives a random, HTTP-only requester cookie, valid for 30 days. The queue
  stores only a hash of this token. The same browser can use **Check HR status** to retrieve
  the answer and citations after approval; a different browser or missing cookie receives
  no request details.
- This is a local prototype receipt, not employee identity verification. Clearing browser
  cookies loses access to the receipt; no employee name or email is currently recorded.
- `POST /api/ask` keeps the faculty response contract, which includes the pending draft for
  evaluation. Treat this endpoint and `python run.py ask --json` as grading/development
  interfaces, not as production employee delivery endpoints.

The approval action does not automatically push an answer; the employee must check status
from the same browser. Reviewer usernames are local prototype identities; provision named HR
accounts and stronger authentication before any real deployment.
