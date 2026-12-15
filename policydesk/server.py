"""FastAPI employee interface and authenticated local HR review workflow.

  GET  /            the chat page
  GET  /health      {"status": "ok", ...}         — used by faculty scripts
  POST /api/ask     {"question": "..."} -> response (docs/RESPONSE_CONTRACT.md)

Faculty run the holdout questions through /api/ask, so keep it working.
"""
import hashlib
import os
import re
import secrets
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from .review_queue import QueueItemClosed, QueueItemNotFound, ReviewerForbidden, route_question

review_security = HTTPBasic(auto_error=False)
REQUESTER_COOKIE = "policydesk_requester"
REQUESTER_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}\Z")

PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PolicyDesk</title><style>
body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:760px;margin:40px auto;padding:0 16px;color:#222}
h1{color:#1F4E5F;margin-bottom:4px}p.sub{color:#666;margin-top:0}
form{display:flex;gap:8px}input{flex:1;padding:10px;font-size:16px;border:1px solid #bbb;border-radius:6px}
button{padding:10px 18px;font-size:16px;background:#1F4E5F;color:#fff;border:0;border-radius:6px;cursor:pointer}
.card{border:1px solid #DCE8EC;border-radius:8px;padding:14px 16px;margin-top:18px}
.badge{display:inline-block;font-size:12px;padding:2px 8px;border-radius:10px;background:#EFF4F6;color:#1F4E5F;margin-right:8px}
.cite{font-size:13px;color:#555;border-left:3px solid #DCE8EC;padding-left:10px;margin-top:8px}.meta{font-size:12px;color:#888;margin-top:10px}
</style></head><body><h1>PolicyDesk</h1><p class="sub">Meridian Group policy assistant</p>
<form id="f"><input id="q" placeholder="Ask about a policy, e.g. How many casual leaves do I get?" autofocus><button>Ask</button></form>
<div id="out"></div><script>
const esc=s=>(s||'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
document.getElementById('f').onsubmit=async e=>{e.preventDefault();const q=document.getElementById('q').value.trim();if(!q)return;
const out=document.getElementById('out');out.insertAdjacentHTML('afterbegin','<div class="card" id="w">Thinking…</div>');
try{const r=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})});
const d=await r.json();document.getElementById('w').remove();
if(d.error){out.insertAdjacentHTML('afterbegin',`<div class="card">Error: ${esc(d.error)}</div>`);return;}
if(d.status==='pending_review'||d.status==='abstained'){let wait='';
try{const w=await fetch('/api/review/wait',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})});const estimate=await w.json();
if(w.ok)wait=` Current queue: ${estimate.pending_questions} pending; estimated wait ${estimate.estimated_wait}.`;
else wait=' Wait estimate is unavailable; HR reviews items oldest first.';}catch(err){wait=' Wait estimate is unavailable; HR reviews items oldest first.';}
const message=d.status==='abstained'?'We could not find this in the policy documents, so it has been sent to HR as a ticket.':'Your question has been sent to HR for review.';
const card=document.createElement('div');card.className='card';
const badge=document.createElement('span');badge.className='badge';badge.textContent=d.status==='abstained'?'HR ticket created':'Pending HR review';
const summary=document.createElement('p');summary.textContent=message+' Reference: '+d.query_id+wait;
const check=document.createElement('button');check.type='button';check.textContent='Check HR status';
const result=document.createElement('div');
check.onclick=async()=>{result.textContent='Checking…';try{const statusResponse=await fetch('/api/employee/requests/'+encodeURIComponent(d.query_id),{cache:'no-store'});const reviewed=await statusResponse.json();
if(!statusResponse.ok){result.textContent='Could not check this request. Use the same browser that submitted it.';return;}
if(reviewed.status==='pending_review'){result.textContent='Still awaiting HR review.';return;}
if(reviewed.status==='rejected'){result.textContent=reviewed.message;check.disabled=true;return;}
result.replaceChildren();result.append(Object.assign(document.createElement('p'),{textContent:reviewed.answer}));
for(const citation of reviewed.citations||[]){const source=document.createElement('div');source.className='cite';source.textContent=citation.document+' — '+citation.section+': '+citation.passage;result.append(source);}
check.disabled=true;}catch(err){result.textContent='Could not check this request. Please try again.';}};
card.append(badge,summary,check,result);out.prepend(card);return;}
const cites=(d.citations||[]).map(c=>`<div class="cite"><b>${esc(c.document)}</b> — ${esc(c.section)}<br>${esc((c.passage||'').slice(0,300))}</div>`).join('');
out.insertAdjacentHTML('afterbegin',`<div class="card"><div><span class="badge">${esc(d.status)}</span><b>${esc(q)}</b></div><p>${esc(d.answer)}</p>${cites}<div class="meta">${d.query_id} · ₹${(d.cost_rs||0).toFixed(4)} · ${d.latency_ms} ms</div></div>`);
}catch(err){document.getElementById('w').textContent='Error: '+err;}};
</script></body></html>"""

REVIEW_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PolicyDesk HR Review</title><style>
body{font-family:system-ui,Arial,sans-serif;max-width:900px;margin:32px auto;padding:0 16px;color:#222}
h1{color:#1F4E5F}.item{border:1px solid #ccd9dd;border-radius:8px;padding:16px;margin:14px 0}
.meta{color:#666;font-size:13px}.source{border-left:3px solid #ccd9dd;padding:8px;margin:8px 0}
.warning{background:#fff4d6;border-left:3px solid #c98b00;padding:8px;margin:8px 0}
textarea{box-sizing:border-box;width:100%;min-height:90px;padding:8px}button{margin:8px 8px 0 0;padding:8px 12px}
</style></head><body><h1>HR review queue</h1><p>Pending items are shown oldest first. Entitlements and limits require senior HR.</p>
<div id="queue">Loading…</div><script>
const queue=document.getElementById('queue');
async function call(path,method='GET',body){const options={method,headers:{'Content-Type':'application/json'}};
if(body)options.body=JSON.stringify(body);const response=await fetch(path,options);
const data=await response.json();if(!response.ok)throw Error(data.detail||'Request failed');return data;}
function el(tag,text,className){const node=document.createElement(tag);node.textContent=text;if(className)node.className=className;return node;}
async function load(){try{const items=await call('/api/review/queue');queue.replaceChildren();
if(!items.length){queue.append(el('p','No pending reviews.'));return;}
for(const item of items){const card=el('section','', 'item');
card.append(el('div',item.route.replace('_',' ').toUpperCase()+' · '+item.query_id,'meta'));
card.append(el('h3',item.question));card.append(el('p','Draft answer: '+item.draft_answer));
for(const citation of item.citations){card.append(el('div',citation.document+' · Source date/version: '+(item.source_dates[citation.document]||'Undated')+' — '+citation.section+': '+citation.passage,'source'));}
for(const warning of item.warnings){card.append(el('div',warning,'warning'));}
const edit=document.createElement('textarea');edit.value=item.draft_answer;edit.setAttribute('aria-label','Edit draft answer');card.append(edit);
const editButton=el('button','Save edit');editButton.onclick=async()=>{try{await call('/api/review/queue/'+encodeURIComponent(item.query_id)+'/edit','POST',{answer:edit.value});await load();}catch(e){alert(e.message);}};
const approve=el('button','Approve');approve.onclick=async()=>{try{await call('/api/review/queue/'+encodeURIComponent(item.query_id)+'/approve','POST',{});await load();}catch(e){alert(e.message);}};
const reject=el('button','Reject');reject.onclick=async()=>{const reason=prompt('Reason for rejection:');if(reason===null)return;
try{await call('/api/review/queue/'+encodeURIComponent(item.query_id)+'/reject','POST',{reason});await load();}catch(e){alert(e.message);}};
card.append(editButton,approve,reject);queue.append(card);}}
catch(e){queue.replaceChildren(el('p','Could not load review queue: '+e.message));}}
load();</script></body></html>"""


class Ask(BaseModel):
    question: str


class EditDraft(BaseModel):
    answer: str


class RejectDraft(BaseModel):
    reason: str


def require_reviewer(credentials: Optional[HTTPBasicCredentials] = Depends(review_security)):
    configured = (
        (os.environ.get("POLICYDESK_FIRST_LINE_USER"), os.environ.get("POLICYDESK_FIRST_LINE_PASSWORD"), "first_line"),
        (os.environ.get("POLICYDESK_SENIOR_HR_USER"), os.environ.get("POLICYDESK_SENIOR_HR_PASSWORD"), "senior_hr"),
    )
    if any(not username or not password for username, password, _ in configured):
        raise HTTPException(status_code=503, detail="Reviewer credentials are not configured in the environment.")
    if configured[0][0] == configured[1][0]:
        raise HTTPException(status_code=503, detail="Reviewer usernames must be distinct.")
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reviewer authentication required.",
            headers={"WWW-Authenticate": "Basic"},
        )
    authenticated_role = None
    for username, password, role in configured:
        user_matches = secrets.compare_digest(credentials.username.encode("utf-8"), username.encode("utf-8"))
        password_matches = secrets.compare_digest(credentials.password.encode("utf-8"), password.encode("utf-8"))
        if user_matches and password_matches:
            authenticated_role = role
    if authenticated_role is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid reviewer credentials.",
            headers={"WWW-Authenticate": "Basic"},
        )
    return {"username": credentials.username, "role": authenticated_role}


def ensure_can_review(item, reviewer):
    if item["route"] == "senior_hr" and reviewer["role"] != "senior_hr":
        raise HTTPException(status_code=403, detail="This item requires a senior HR reviewer.")


def make_app(desk):
    app = FastAPI(title="PolicyDesk")

    @app.get("/", response_class=HTMLResponse)
    def page():
        return PAGE

    @app.get("/review", response_class=HTMLResponse)
    def review_page(reviewer=Depends(require_reviewer)):
        return REVIEW_PAGE

    @app.get("/health")
    def health():
        m = desk.index.meta
        return {"status": "ok", "documents": m.get("documents"), "chunks": m.get("chunks"), "embedder": m.get("embedder"),
                "vector_store": m.get("vector_store"), "llm": desk.cfg["llm"]["backend"], "model": desk.cfg["llm"]["model"]}

    @app.post("/api/ask")
    def ask(body: Ask, request: Request, response: Response):
        q = body.question.strip()
        if not q:
            return JSONResponse({"error": "question is required"}, status_code=400)
        token = request.cookies.get(REQUESTER_COOKIE)
        if not token or not REQUESTER_TOKEN_PATTERN.fullmatch(token):
            token = secrets.token_urlsafe(32)
            response.set_cookie(
                REQUESTER_COOKIE,
                token,
                max_age=60 * 60 * 24 * 30,
                httponly=True,
                secure=request.url.scheme == "https",
                samesite="strict",
                path="/",
            )
        requester_id = hashlib.sha256(token.encode("ascii")).hexdigest()
        try:
            return desk.answer(q, requester_id=requester_id).to_dict()
        except Exception as e:  # report, do not crash the server
            return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)

    @app.get("/api/employee/requests/{query_id}")
    def employee_request(query_id: str, request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        token = request.cookies.get(REQUESTER_COOKIE)
        if not token or not REQUESTER_TOKEN_PATTERN.fullmatch(token):
            raise HTTPException(status_code=404, detail="Request not found.")
        requester_id = hashlib.sha256(token.encode("ascii")).hexdigest()
        try:
            return desk.review_queue.employee_status(query_id, requester_id)
        except QueueItemNotFound:
            raise HTTPException(status_code=404, detail="Request not found.") from None

    @app.get("/api/review/queue")
    def review_queue(status: str = "pending", route: Optional[str] = None,
                     reviewer=Depends(require_reviewer)):
        if status not in ("pending", "approved", "rejected"):
            raise HTTPException(status_code=400, detail="status must be pending, approved, or rejected.")
        if route not in (None, "first_line", "senior_hr"):
            raise HTTPException(status_code=400, detail="route must be first_line or senior_hr.")
        if reviewer["role"] == "first_line" and route == "senior_hr":
            raise HTTPException(status_code=403, detail="Senior HR queue access is required.")
        visible_route = "first_line" if reviewer["role"] == "first_line" else route
        return desk.review_queue.list_items(status, visible_route)

    @app.post("/api/review/wait")
    def review_wait(body: Ask):
        question = body.question.strip()
        if not question:
            raise HTTPException(status_code=400, detail="question is required.")
        return desk.review_queue.wait_estimate(route_question(question))

    @app.get("/api/review/queue/{query_id}")
    def review_item(query_id: str, reviewer=Depends(require_reviewer)):
        try:
            item = desk.review_queue.get_item(query_id)
        except QueueItemNotFound:
            raise HTTPException(status_code=404, detail="Review item not found.") from None
        ensure_can_review(item, reviewer)
        return item

    @app.get("/api/review/queue/{query_id}/audit")
    def review_audit(query_id: str, reviewer=Depends(require_reviewer)):
        try:
            item = desk.review_queue.get_item(query_id)
            ensure_can_review(item, reviewer)
            return desk.review_queue.audit_events(query_id)
        except QueueItemNotFound:
            raise HTTPException(status_code=404, detail="Review item not found.") from None

    @app.post("/api/review/queue/{query_id}/edit")
    def edit_review_item(query_id: str, body: EditDraft, reviewer=Depends(require_reviewer)):
        answer = body.answer.strip()
        if not answer:
            raise HTTPException(status_code=400, detail="Edited answer cannot be empty.")
        try:
            item = desk.review_queue.get_item(query_id)
            ensure_can_review(item, reviewer)
            return desk.review_queue.edit(query_id, reviewer["username"], reviewer["role"], answer)
        except QueueItemNotFound:
            raise HTTPException(status_code=404, detail="Review item not found.") from None
        except QueueItemClosed:
            raise HTTPException(status_code=409, detail="Review item is already closed.") from None
        except ReviewerForbidden:
            raise HTTPException(status_code=403, detail="This item requires a senior HR reviewer.") from None

    @app.post("/api/review/queue/{query_id}/approve")
    def approve_review_item(query_id: str, reviewer=Depends(require_reviewer)):
        try:
            item = desk.review_queue.get_item(query_id)
            ensure_can_review(item, reviewer)
            return desk.review_queue.decide(query_id, reviewer["username"], reviewer["role"], "approved")
        except QueueItemNotFound:
            raise HTTPException(status_code=404, detail="Review item not found.") from None
        except QueueItemClosed:
            raise HTTPException(status_code=409, detail="Review item is already closed.") from None
        except ReviewerForbidden:
            raise HTTPException(status_code=403, detail="This item requires a senior HR reviewer.") from None

    @app.post("/api/review/queue/{query_id}/reject")
    def reject_review_item(query_id: str, body: RejectDraft, reviewer=Depends(require_reviewer)):
        reason = body.reason.strip()
        if not reason:
            raise HTTPException(status_code=400, detail="A rejection reason is required.")
        try:
            item = desk.review_queue.get_item(query_id)
            ensure_can_review(item, reviewer)
            return desk.review_queue.decide(query_id, reviewer["username"], reviewer["role"], "rejected", reason)
        except QueueItemNotFound:
            raise HTTPException(status_code=404, detail="Review item not found.") from None
        except QueueItemClosed:
            raise HTTPException(status_code=409, detail="Review item is already closed.") from None
        except ReviewerForbidden:
            raise HTTPException(status_code=403, detail="This item requires a senior HR reviewer.") from None

    return app


def serve(desk, host, port):
    import uvicorn
    print(f"PolicyDesk is running at http://{host}:{port}   (press Ctrl+C to stop)")
    # One worker: the cost log and query ids are written by a single process.
    uvicorn.run(make_app(desk), host=host, port=port, workers=1, log_level="warning")
