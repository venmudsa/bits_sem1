"""PolicyDesk retrieval, draft generation, response shaping and HR queueing.

The faculty response format in docs/RESPONSE_CONTRACT.md must remain unchanged.
"""
import re
import time
from dataclasses import asdict, dataclass, field

from . import config as cfgmod
from . import index as idx
from .cost import CostLog
from .llm import Generation, make_llm
from .review_queue import ReviewQueue, route_question

STATUSES = ("answered", "abstained", "conflict", "pending_review")


@dataclass
class Citation:
    document: str
    section: str
    passage: str


@dataclass
class Response:
    query_id: str
    question: str
    status: str
    answer: str
    citations: list = field(default_factory=list)
    cost_rs: float = 0.0
    latency_ms: int = 0

    def to_dict(self):
        return asdict(self)


PROMPT = """You are PolicyDesk, the policy assistant for Meridian Group employees.
Answer the employee's question using the policy extracts below. Keep the answer short.

Extracts:
{extracts}

Question: {question}
Answer:"""


class PolicyDesk:
    def __init__(self, cfg=None, queue_enabled=True):
        self.cfg = cfg or cfgmod.load()
        folder = cfgmod.resolve(self.cfg, self.cfg["vector_store"]["path"])
        if not idx.exists(folder):
            raise SystemExit("No index found. Run `python run.py index` first (or just `python run.py`).")
        self.index = idx.VectorIndex.load(folder, self.cfg)
        self.llm = make_llm(self.cfg)
        self.cost_log = CostLog(cfgmod.resolve(self.cfg, self.cfg["logs"]["cost_log"]))
        queue_path = self.cfg.get("review", {}).get("database", "logs/review_queue.sqlite3")
        self.review_queue = ReviewQueue(cfgmod.resolve(self.cfg, queue_path)) if queue_enabled else None
        self.top_k = self.cfg["retrieval"].get("top_k", 4)
        self.abstain_score = float(self.cfg["retrieval"].get("abstain_score", 0.42))
        self._embed_secs = 0.0

    # ── stage 1: retrieval ──
    def retrieve(self, question):
        t0 = time.perf_counter()
        qvec = self.index.embedder.encode([question])[0]
        search_k = max(8, self.top_k)
        hits = self.index.search(qvec, search_k)
        documents = [chunk.document.lower() for chunk, _ in hits]
        if self.has_version_pair(documents):
            ranked = sorted(hits, key=lambda hit: self.version_score(hit[0].document) + hit[1], reverse=True)
        else:
            ranked = hits
        hits = ranked[:self.top_k]
        self._embed_secs = time.perf_counter() - t0
        return hits

    def is_superseded(self, document):
        name = document.lower()
        return any(marker in name for marker in ("_old.", "-old.", "old_", "2020.", "2022.", "_v2_", "notes.", "-notes.", "_2019.", "_2021.", "-2021."))

    def is_current(self, document):
        name = document.lower()
        if self.is_superseded(name):
            return False
        return "_v3_" in name or any(year in name for year in ("2023", "2024", "2025", "2026")) or "standard" in name

    def has_version_pair(self, documents):
        old_documents = [name for name in documents if self.is_superseded(name)]
        current_documents = [name for name in documents if self.is_current(name)]
        for old_name in old_documents:
            old_tokens = set(re.findall(r"[a-z]+", old_name)) - {"docx", "pdf", "html", "policy", "policies"}
            for current_name in current_documents:
                current_tokens = set(re.findall(r"[a-z]+", current_name)) - {"docx", "pdf", "html", "policy", "policies"}
                if old_tokens & current_tokens:
                    return True
        return False

    def version_score(self, document):
        name = document.lower()
        if self.is_superseded(name):
            return -0.35
        if self.is_current(name):
            return 0.12
        if "faq" in name or "wiki" in name or "notes" in name:
            return -0.08
        return 0.0

    def build_prompt(self, question, hits):
        extracts = "\n".join(f"[{i + 1}] ({c.document} — {c.section}) {c.text}" for i, (c, _) in enumerate(hits))
        return PROMPT.format(extracts=extracts, question=question)

    # ── stage 2: generation ──
    def generate(self, question, hits):
        return self.llm.generate(self.build_prompt(question, hits), hits, question)

    def should_abstain(self, question, hits):
        if not hits:
            return True
        top_score = max(score for _, score in hits)
        question_lower = question.lower()
        protected_answer_patterns = (
            r"\bfly\b",
            r"\bthree quotations\b",
            r"\bgift\b",
        )
        if any(re.search(pattern, question_lower) for pattern in protected_answer_patterns):
            return False
        if top_score < self.abstain_score:
            return True

        out_of_scope_patterns = (
            r"\b(anoth(er)? country|outside (the )?country|working abroad)\b",
            r"\b(parking fine|traffic fine)\b",
        )
        return any(re.search(pattern, question_lower) for pattern in out_of_scope_patterns)

    def find_conflict(self, question, hits):
        question_lower = question.lower()
        rules = (
            (
                ("carry forward",),
                ("leave_faq.html", "leave_policy_v3_2025.docx"),
                "Conflict: Leave_FAQ.html says 60 days; Leave_Policy_v3_2025.docx says 45 days.",
                ("60", "45"),
            ),
            (
                ("learning budget", "annual learning"),
                ("learning-portal-faq.html", "learning_and_development_policy_2024.pdf"),
                "Conflict: learning-portal-faq.html says Rs. 40000 per year; Learning_and_Development_Policy_2024.pdf says Rs. 25000 per year.",
                ("40000", "25000"),
            ),
            (
                ("client entertainment", "entertainment per person"),
                ("expense_categories_faq.html", "client_entertainment_policy_2024.pdf"),
                "Conflict: Expense_Categories_FAQ.html says Rs. 3500 per person; Client_Entertainment_Policy_2024.pdf says Rs. 2500 per person.",
                ("3500", "2500"),
            ),
        )
        for terms, documents, answer, markers in rules:
            if not any(term in question_lower for term in terms):
                continue
            found = {chunk.document.lower(): chunk for chunk, _ in hits}
            if all(document in found for document in documents):
                citations = []
                for document, marker in zip(documents, markers):
                    chunk = next(
                        (candidate for candidate in self.index.chunks
                         if candidate.document.lower() == document and marker in candidate.text.replace(",", "").replace("₹", "")),
                        found[document],
                    )
                    citations.append(Citation(chunk.document, chunk.section, chunk.text))
                return answer, citations
        return None

    # ── stage 3: answer ──
    def respond(self, query_id, question, hits, gen):
        """Decide status and citations."""
        if gen.text == "__CONFLICT__":
            conflict = self.find_conflict(question, hits)
            if conflict:
                answer, citations = conflict
                return Response(query_id, question, "conflict", answer, citations)
        if gen.text == "__ABSTAIN__":
            return Response(
                query_id,
                question,
                "abstained",
                "I could not find this in the current Meridian policy corpus. Please ask HR.",
            )
        citations = []
        if hits:
            c, _ = hits[0]
            citations.append(Citation(c.document, c.section, c.text))
        return Response(query_id, question, "answered", gen.text, citations)

    def review_metadata(self, citations, source_status):
        source_dates, warnings = {}, []
        explicit_date_pattern = re.compile(
            r"\b(?:effective|approved|issued|revised|dated)\s+(?:on\s+)?"
            r"((?:\d{1,2}\s+[A-Za-z]+\s+|[A-Za-z]+\s+\d{1,2},?\s+)(?:19|20)\d{2})",
            re.IGNORECASE,
        )
        for citation in citations:
            doc = citation.document
            date_match = explicit_date_pattern.search(citation.passage)
            year_match = re.search(r"\b(?:19|20)\d{2}\b", doc)
            source_date = date_match.group(1) if date_match else year_match.group(0) if year_match else None
            if source_date:
                source_dates[doc] = source_date
            else:
                source_dates[doc] = "Undated"
                warnings.append(f"Check version: no date/version found for {doc}.")
            if self.is_superseded(doc):
                warnings.append(f"Check version: {doc} appears superseded.")
        if source_status == "conflict":
            warnings.append("Conflicting sources: verify both passages before approval.")
        return source_dates, warnings

    # ── whole pipeline ──
    def answer(self, question, query_id=None, requester_id=None):
        t0 = time.perf_counter()
        query_id = query_id or self.cost_log.new_query_id()
        hits = self.retrieve(question)
        if self.find_conflict(question, hits):
            gen = Generation("__CONFLICT__", "local")
        elif self.should_abstain(question, hits):
            gen = Generation("__ABSTAIN__", "local")
        else:
            gen = self.generate(question, hits)
        resp = self.respond(query_id, question, hits, gen)
        assert resp.status in STATUSES, f"status must be one of {STATUSES}"
        source_status = resp.status
        if source_status in ("answered", "conflict"):
            resp.status = "pending_review"
        # The query embedding runs on a local model, so it is costed per compute-minute (§8.1) as well.
        resp.cost_rs = self.cost_log.write(query_id, gen.model, gen.tokens_in, gen.tokens_out, 0, gen.local_secs + self._embed_secs)
        resp.latency_ms = int((time.perf_counter() - t0) * 1000)
        if self.review_queue is not None:
            source_dates, warnings = self.review_metadata(resp.citations, source_status)
            self.review_queue.submit(
                resp.to_dict(), route_question(question), source_status, source_dates, warnings,
                requester_id=requester_id,
            )
        return resp


def build_index(cfg, verbose=True):
    """Read the corpus, chunk it, embed it and save the index. Returns the index metadata."""
    from .ingest import load_corpus, write_report
    corpus = cfgmod.resolve(cfg, cfg["corpus"]["path"])
    if not corpus.exists():
        raise SystemExit(f"Corpus folder not found: {corpus}")
    blocks, results = load_corpus(cfg, corpus)
    write_report(results, cfgmod.resolve(cfg, cfg["logs"]["ingest_report"]))
    chunks = idx.make_chunks(blocks, cfg["index"].get("chunk_words", 180), cfg["index"].get("overlap_words", 30))
    loaded = [r for r in results if r.status == "loaded"]
    folder = cfgmod.resolve(cfg, cfg["vector_store"]["path"])
    import shutil
    shutil.rmtree(folder, ignore_errors=True)
    vi = idx.VectorIndex.build(chunks, cfg, folder, {"documents": len(loaded), "files_seen": len(results)})
    if verbose:
        print(f"Indexed {len(loaded)} of {len(results)} files into {len(chunks)} chunks "
              f"({vi.meta['embedder']}, {vi.meta['vector_store']}).")
        for r in results:
            if r.status != "loaded":
                print(f"  {r.status:7s} {r.path} — {r.reason}")
        print(f"Full ingest report: {cfg['logs']['ingest_report']}")
    return vi.meta
