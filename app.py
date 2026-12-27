#!/usr/bin/env python3
"""Contextiva — original $0 local memory API prototype.

Stdlib only. Stores memories in SQLite, ranks search with a small
BM25-style lexical scorer (works for English + Bangla script tokens).
No external calls, no copied code/brand.
"""
import json, math, os, re, sqlite3, time, uuid, hashlib, secrets
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote
try:
    from embeddings import embed as _embed, cosine as _cosine, stem as _stem
    from embeddings import concept_of as _concept_of, concepts_in as _concepts_in
except ImportError:  # package-style import fallback
    from .embeddings import embed as _embed, cosine as _cosine, stem as _stem
    from .embeddings import concept_of as _concept_of, concepts_in as _concepts_in

_here = os.path.dirname(__file__)
DB_PATH = (os.environ.get("CONTEXTIVA_DB") or os.environ.get("EVERMIND_DB")  # legacy env
           or (os.path.join(_here, "evermind.db") if os.path.exists(os.path.join(_here, "evermind.db"))
               and not os.path.exists(os.path.join(_here, "contextiva.db"))
               else os.path.join(_here, "contextiva.db")))
API_KEY = os.environ.get("CONTEXTIVA_API_KEY", "")  # optional; empty = local open
# include combining marks + Bengali block so Bangla words stay whole tokens
TOKEN_RE = re.compile(r"(?:[^\W_]|[̀-ͯঀ-৿])+", re.UNICODE)

# Question/function words carry no retrieval signal and made no-answer
# queries match everything ("what is Rina's passport..." -> birthday).
# Negation words are deliberately NOT stopwords (contradiction detection).
STOPWORDS = {"what","when","where","which","who","whom","whose","why","how",
    "is","are","was","were","be","been","being","am","do","does","did","done",
    "the","a","an","and","or","of","to","in","on","at","for","with","by",
    "from","as","it","its","this","that","these","those","she","he","her",
    "his","hers","him","they","them","their","we","our","you","your","i","me",
    "my","mine","must","because","about","into","over","after","before",
    "কী","কোন","কোথায়","কবে","কেমন","কত","আমার","আমি","আমাদের","করে","করি",
    "হয়","হলো","এবং","এর","তে","থেকে","জন্য","amar","ami","ki","kore","korey"}
def tokens(text):
    return [_stem(t.lower()) for t in TOKEN_RE.findall(text or "")
            if len(t) > 1 and t.lower() not in STOPWORDS]

NEG={"not","never","no","dont","doesnt","isnt","arent","hate","hates","dislike","dislikes","stopped","quit"}
ANTONYMS=[({"love","loves","like","likes","prefer","prefers"},{"hate","hates","dislike","dislikes","avoid","avoids"}),
          ({"always"},{"never"}),({"yes"},{"no"})]
SECRET_RE=re.compile(r"(sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{8,}|AKIA[0-9A-Z]{12,}|Bearer\s+[A-Za-z0-9._-]{8,}|password\s*[:=]\s*\S+)",re.I)
def redact(text): return SECRET_RE.sub("[REDACTED]",text or "")
ENT_RE=re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b")
REL_RE=re.compile(r"^(.+?)\s+(lives in|works at|works for|likes|loves|hates|prefers|bought|owns|is|are|budget is)\s+(.+)$",re.I)
_ENT_STOP={"The","Her","His","She","He","They","It","This","That","Memory",
           "Customers","Customer","Repeat","Foreign","Accounting","Green","Tea"}
def extract_graph(content):
    ents=sorted({e for e in ENT_RE.findall(content) if e not in _ENT_STOP})
    m=REL_RE.match(content.strip().rstrip(".")); edges=[]
    if m: edges.append({"subject":m.group(1).strip(),"relation":m.group(2).lower(),"object":m.group(3).strip()})
    return {"entities":ents,"edges":edges}
KEY_RE=re.compile(r"^(.{2,60}?)\s+(?:is|are|lives in|works at|budget is|favorite\w* is|prefers?)\s+(.+)$",re.I)

def auto_importance(content):
    t=set(tokens(content)); score=0.4
    if t & {"important","remember","always","never","birthday","goal","prefer","prefers","favorite","allergy","deadline"}: score+=0.35
    if re.search(r"\b(my name is|i am|i live|remember that)\b",content,re.I): score+=0.2
    if len(content)>160: score+=0.05
    return round(min(1.0,score),3)

def effective_importance(mem, now=None):
    """Exponential decay; important memories decay far slower (half-life 7d..~1y)."""
    now=now if now is not None else time.time()
    base=float(mem.get("importance",0.5))
    ref=mem.get("last_accessed_at") or mem.get("updated_at") or mem["created_at"]
    age_days=max(0.0,(now-ref)/86400)
    half_life=7+base*353
    return round(base*(0.5**(age_days/half_life)),6)

def _key_value(content):
    m=KEY_RE.match(content.strip().rstrip("."))
    if not m: return None
    key=" ".join(tokens(m.group(1))); val=" ".join(tokens(m.group(2)))
    return (key,val) if key and val else None

def contradiction_pair(a,b):
    """Return reason string if two memories likely contradict, else None."""
    ka,kb=_key_value(a["content"]),_key_value(b["content"])
    if ka and kb and ka[0]==kb[0] and ka[1]!=kb[1]:
        return f"same subject '{ka[0]}' with different values: '{ka[1]}' vs '{kb[1]}'"
    ta,tb=set(tokens(a["content"])),set(tokens(b["content"]))
    if not ta or not tb: return None
    overlap=len(ta&tb)/min(len(ta),len(tb))
    if overlap>=0.5 and bool(ta&NEG)!=bool(tb&NEG):
        return "negation flip on overlapping statement"
    for pos,neg in ANTONYMS:
        if overlap>=0.35 and ((ta&pos and tb&neg) or (ta&neg and tb&pos)):
            return "opposite preference/stance on overlapping statement"
    return None

class Store:
    def __init__(self, path=DB_PATH):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        # WAL + NORMAL: many small commits (add/version/audit) were fsync-bound.
        # Tradeoff: last transaction can be lost on OS crash, not on app crash.
        try:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
        except Exception:
            pass
        self._index = {}  # ns -> cached tokens/embeddings/postings (validated vs DB)
        self._defer = 0   # >0: batch mode, commit once at the end
        self.db.execute("""CREATE TABLE IF NOT EXISTS memories(
            id TEXT PRIMARY KEY, namespace TEXT NOT NULL, custom_id TEXT,
            content TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}',
            created_at REAL NOT NULL, UNIQUE(namespace, custom_id))""")
        cols={r[1] for r in self.db.execute("PRAGMA table_info(memories)")}
        for name,ddl in [("importance","REAL NOT NULL DEFAULT 0.5"),
                         ("updated_at","REAL"),("last_accessed_at","REAL"),
                         ("access_count","INTEGER NOT NULL DEFAULT 0")]:
            if name not in cols:
                self.db.execute(f"ALTER TABLE memories ADD COLUMN {name} {ddl}")
        self.db.execute("""CREATE TABLE IF NOT EXISTS memory_versions(
            vid INTEGER PRIMARY KEY AUTOINCREMENT, memory_id TEXT NOT NULL,
            namespace TEXT NOT NULL, custom_id TEXT, content TEXT NOT NULL,
            metadata TEXT NOT NULL DEFAULT '{}', importance REAL NOT NULL DEFAULT 0.5,
            valid_from REAL NOT NULL, valid_to REAL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS blocks(namespace TEXT,label TEXT,content TEXT,limit_chars INTEGER DEFAULT 2000,updated_at REAL,PRIMARY KEY(namespace,label))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,namespace TEXT,action TEXT,detail TEXT,at REAL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS feedback(memory_id TEXT,namespace TEXT,score REAL,note TEXT,at REAL)""")
        self.db.execute("CREATE TABLE IF NOT EXISTS waitlist(email TEXT PRIMARY KEY,tool TEXT,source TEXT,created_at REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS api_keys(key_hash TEXT PRIMARY KEY,namespace TEXT NOT NULL,label TEXT,created_at REAL,revoked_at REAL)")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_mem_ns ON memories(namespace)")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_mem_ns_custom ON memories(namespace,custom_id)")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_ver_ns ON memory_versions(namespace)")
        self.db.commit()

    def _commit(self):
        if not self._defer:
            self.db.commit()

    # ---- in-memory index (tokens/embeddings/postings), DB-validated ----
    def _ns_index(self, namespace):
        # Cheap validation (max rowid). Single-writer assumption: an external
        # in-place UPDATE/DELETE by another process may not be noticed until
        # an insert happens; own mutations maintain the index incrementally.
        version = (self.db.execute("SELECT COALESCE(MAX(rowid),0) m FROM memories").fetchone()["m"],)
        idx = self._index.get(namespace)
        if idx and idx["version"] == version:
            return idx
        docs = {}
        for d in self.list(namespace, limit=1000000):
            docs[d["id"]] = d
        idx = {"version": version, "docs": docs, "tokens": {}, "embeds": {},
               "tf": {}, "concepts": {},
               "postings": {}, "concept_postings": {}, "keys": {}, "stance": set()}
        for d in docs.values():
            self._index_doc(idx, d)
        idx["total_len"] = sum(len(t) for t in idx["tokens"].values())
        idx["avg_len"] = (idx["total_len"] / max(len(docs), 1)) or 1
        idx["df"] = Counter()
        for t in idx["tokens"].values():
            idx["df"].update(set(t))
        self._index[namespace] = idx
        return idx

    def _index_remove(self, idx, mid):
        old = idx["docs"].pop(mid, None)
        if not old:
            return
        toks = idx["tokens"].pop(mid, [])
        idx["tf"].pop(mid, None)
        old_concepts = idx["concepts"].pop(mid, set())
        idx["embeds"].pop(mid, None)
        idx["total_len"] -= len(toks)
        for t in set(toks):
            idx["postings"].get(t, set()).discard(mid)
            idx["df"][t] -= 1
            if idx["df"][t] <= 0:
                del idx["df"][t]
        for c in old_concepts:
            idx["concept_postings"].get(c, set()).discard(mid)
        kv = _key_value(old["content"])
        if kv:
            idx["keys"].get(kv[0], set()).discard(mid)
        idx["stance"].discard(mid)

    def _index_upsert(self, namespace, doc):
        idx = self._index.get(namespace)
        if idx is None:
            return  # built lazily on first search/contradiction need
        self._index_remove(idx, doc["id"])
        idx["docs"][doc["id"]] = doc
        self._index_doc(idx, doc)
        idx["total_len"] += len(idx["tokens"][doc["id"]])
        for t in set(idx["tokens"][doc["id"]]):
            idx["df"][t] += 1
        idx["avg_len"] = (idx["total_len"] / max(len(idx["docs"]), 1)) or 1
        idx["version"] = (self.db.execute("SELECT COALESCE(MAX(rowid),0) m FROM memories").fetchone()["m"],)

    @staticmethod
    def _index_doc(idx, d):
        toks = tokens(d["content"])
        idx["tokens"][d["id"]] = toks
        idx["tf"][d["id"]] = Counter(toks)
        idx["concepts"][d["id"]] = _concepts_in(d["content"])
        idx["embeds"][d["id"]] = _embed(d["content"])
        for t in set(toks):
            idx["postings"].setdefault(t, set()).add(d["id"])
        for c in idx["concepts"][d["id"]]:
            idx["concept_postings"].setdefault(c, set()).add(d["id"])
        kv = _key_value(d["content"])
        if kv:
            idx["keys"].setdefault(kv[0], set()).add(d["id"])
        tset = set(toks)
        if tset & NEG or any(tset & side for pair in ANTONYMS for side in pair):
            idx["stance"].add(d["id"])

    def _invalidate(self, namespace):
        self._index.pop(namespace, None)
    def _audit(self,ns,action,detail=""):
        self.db.execute("INSERT INTO audit(namespace,action,detail,at) VALUES(?,?,?,?)",(ns,action,str(detail)[:200],time.time())); self._commit()
    def _version(self, mem, valid_from):
        self.db.execute("UPDATE memory_versions SET valid_to=? WHERE memory_id=? AND valid_to IS NULL",(valid_from,mem["id"]))
        self.db.execute("INSERT INTO memory_versions(memory_id,namespace,custom_id,content,metadata,importance,valid_from) VALUES(?,?,?,?,?,?,?)",
                        (mem["id"],mem["namespace"],mem.get("custom_id"),mem["content"],json.dumps(mem.get("metadata") or {}),mem.get("importance",0.5),valid_from))

    def add(self, namespace, content, metadata=None, custom_id=None, importance=None, created_at=None):
        if not namespace or not (content or "").strip():
            raise ValueError("namespace and non-empty content are required")
        imp=auto_importance(content) if importance is None else max(0.0,min(1.0,float(importance)))
        now=float(created_at) if created_at is not None else time.time()
        if custom_id:
            row=self.db.execute("SELECT id FROM memories WHERE namespace=? AND custom_id=?",(namespace,custom_id)).fetchone()
            if row:
                self.db.execute("UPDATE memories SET content=?,metadata=?,importance=?,updated_at=? WHERE id=?",
                                (redact(content),json.dumps(metadata or {}),imp,now,row["id"]))
                mem=self.get(namespace,row["id"]); self._version(mem,now); self._commit()
                self._index_upsert(namespace,mem)
                mem["contradictions"]=self._contradictions_for(namespace,mem); mem["graph"]=extract_graph(mem["content"]); self._audit(namespace,"update",mem["id"])
                return mem
        mid=custom_id or uuid.uuid4().hex
        # id collision with different namespace/custom_id: mint fresh id
        if self.db.execute("SELECT 1 FROM memories WHERE id=?",(mid,)).fetchone():
            mid=uuid.uuid4().hex
        self.db.execute("INSERT INTO memories(id,namespace,custom_id,content,metadata,created_at,importance,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                        (mid,namespace,custom_id,redact(content),json.dumps(metadata or {}),now,imp,now))
        mem=self.get(namespace,mid); self._version(mem,now); self._commit()
        self._index_upsert(namespace,mem)
        mem["contradictions"]=self._contradictions_for(namespace,mem); mem["graph"]=extract_graph(mem["content"]); self._audit(namespace,"add",mem["id"])
        return mem

    def _contra_candidates(self, namespace, mem):
        """Only docs that can possibly contradict mem: same subject key, or
        stance-bearing docs sharing a token, or (mem has stance) docs sharing
        mem's rarest token. Was: scan + retokenize every memory on every add
        (quadratic ingest: 1k memories = 22s)."""
        idx=self._ns_index(namespace)
        cand=set()
        kv=_key_value(mem["content"])
        if kv: cand |= idx["keys"].get(kv[0],set())
        mtoks=set(tokens(mem["content"]))
        if len(idx["stance"]) > 200 and mtoks:
            rarest=min(mtoks, key=lambda t: len(idx["postings"].get(t,())))
            cand |= idx["postings"].get(rarest,set()) & idx["stance"]
        else:
            for mid in idx["stance"]:
                if mtoks & set(idx["tokens"].get(mid,[])): cand.add(mid)
        mem_stance = bool(mtoks & NEG) or any(mtoks & side for pair in ANTONYMS for side in pair)
        if mem_stance and mtoks:
            rarest=min(mtoks, key=lambda t: len(idx["postings"].get(t,())))
            cand |= idx["postings"].get(rarest,set())
        cand.discard(mem["id"])
        return [idx["docs"][mid] for mid in cand if mid in idx["docs"]]

    def _contradictions_for(self, namespace, mem):
        out=[]
        for o in self._contra_candidates(namespace, mem):
            r=contradiction_pair(mem,o)
            if r: out.append({"with_id":o["id"],"with_content":o["content"],"reason":r})
        return out

    def contradictions(self, namespace):
        idx=self._ns_index(namespace); out=[]; seen=set()
        for a in list(idx["docs"].values()):
            for b in self._contra_candidates(namespace,a):
                pair=tuple(sorted((a["id"],b["id"])))
                if pair in seen: continue
                seen.add(pair)
                r=contradiction_pair(a,b)
                if r: out.append({"a_id":a["id"],"a":a["content"],"b_id":b["id"],"b":b["content"],"reason":r})
        return out

    def get(self, namespace, mid):
        r = self.db.execute("SELECT * FROM memories WHERE namespace=? AND id=?", (namespace, mid)).fetchone()
        return self._row(r) if r else None

    def list(self, namespace, limit=50, as_of=None):
        if as_of is not None:  # time-travel: version valid at that instant
            rows=self.db.execute("""SELECT memory_id AS id,namespace,custom_id,content,metadata,importance,
                valid_from AS created_at,valid_from AS updated_at,NULL AS last_accessed_at,0 AS access_count
                FROM memory_versions WHERE namespace=? AND valid_from<=? AND (valid_to IS NULL OR valid_to>?)
                ORDER BY valid_from DESC LIMIT ?""",(namespace,float(as_of),float(as_of),limit)).fetchall()
            return [self._row(r) for r in rows]
        rows = self.db.execute("SELECT * FROM memories WHERE namespace=? ORDER BY created_at DESC LIMIT ?",
                               (namespace, limit)).fetchall()
        return [self._row(r) for r in rows]

    def delete(self, namespace, mid, deleted_at=None):
        cur = self.db.execute("DELETE FROM memories WHERE namespace=? AND id=?", (namespace, mid))
        if cur.rowcount:
            self.db.execute("UPDATE memory_versions SET valid_to=? WHERE memory_id=? AND valid_to IS NULL",
                            (float(deleted_at) if deleted_at is not None else time.time(),mid))
            idx=self._index.get(namespace)
            if idx is not None:
                self._index_remove(idx,mid)
                idx["avg_len"]=(idx["total_len"]/max(len(idx["docs"]),1)) or 1
                idx["version"]=(self.db.execute("SELECT COALESCE(MAX(rowid),0) m FROM memories").fetchone()["m"],)
        self._commit()
        return cur.rowcount > 0

    @staticmethod
    def _row(r):
        d={"id": r["id"], "namespace": r["namespace"], "custom_id": r["custom_id"],
                "content": r["content"], "metadata": json.loads(r["metadata"]),
                "created_at": r["created_at"]}
        for k in ("importance","updated_at","last_accessed_at","access_count"):
            try: d[k]=r[k]
            except Exception: d[k]=None
        return d

    def search(self, namespace, query, limit=5, as_of=None, now=None, filters=None, mode="hybrid"):
        """Hybrid ranking: BM25 lexical + local $0 semantic concept-vectors.
        mode: hybrid (default) | lexical | semantic. Namespace-isolated.
        Relevance gate: a hit must cover >1/3 of query content terms (exact
        token or shared concept), or be a very strong semantic match — so
        no-answer questions return [] instead of nearest junk."""
        q = tokens(query)
        if not q:
            return []
        if as_of is not None:  # time-travel: historical docs, no index
            docs = self.list(namespace, limit=1000000, as_of=as_of)
            doc_tokens = {d["id"]: tokens(d["content"]) for d in docs}
            embeds = {d["id"]: _embed(d["content"]) for d in docs}
            tf_cache = {i: Counter(t) for i, t in doc_tokens.items()}
            concept_cache = {d["id"]: _concepts_in(d["content"]) for d in docs}
            df = Counter()
            for t in doc_tokens.values():
                df.update(set(t))
            avg_len = (sum(len(t) for t in doc_tokens.values()) / max(len(docs), 1)) or 1
            cand_ids = [d["id"] for d in docs]
            by_id = {d["id"]: d for d in docs}
            n = len(docs)
        else:
            idx = self._ns_index(namespace)
            by_id, doc_tokens, embeds = idx["docs"], idx["tokens"], idx["embeds"]
            tf_cache, concept_cache = idx["tf"], idx["concepts"]
            df, avg_len, n = idx["df"], idx["avg_len"], len(by_id)
            if not n:
                return []
            cand = set()
            for term in set(q):
                cand |= idx["postings"].get(term, set())
                c = _concept_of(term)
                if c:
                    cand |= idx["concept_postings"].get(c, set())
            # Few candidates (typos/trigram-only matches): fall back to full scan.
            cand_ids = list(cand) if len(cand) >= limit else list(by_id.keys())
        if filters:
            cand_ids = [i for i in cand_ids
                        if all(str(by_id[i].get("metadata", {}).get(k)) == str(v)
                               for k, v in filters.items())]
        k1, b = 1.5, 0.75
        q_vec = _embed(query) if mode != "lexical" else None
        q_concepts = [_concept_of(t) for t in q]
        # Stage 1 (cheap): lexical + coverage for every candidate.
        # Stage 2: cosine semantic only for the top 300 — cosine over
        # thousands of common-token candidates dominated search latency.
        stage1 = []
        for mid in cand_ids:
            toks = doc_tokens[mid]
            tf = tf_cache[mid]; score = 0.0
            for term in q:
                if term not in tf:
                    continue
                idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
                denom = tf[term] + k1 * (1 - b + b * len(toks) / avg_len)
                score += idf * tf[term] * (k1 + 1) / denom
            doc_concepts = concept_cache[mid] if mode != "lexical" else set()
            covered = sum(1 for t, c in zip(q, q_concepts)
                          if t in tf or (c and c in doc_concepts))
            stage1.append((score + 2.0 * covered / len(q), mid, score, covered / len(q)))
        if len(stage1) > 300:
            stage1 = sorted(stage1, key=lambda x: -x[0])[:300]
        scored = []
        for _proxy, mid, score, coverage in stage1:
            doc = by_id[mid]
            sem = _cosine(q_vec, embeds[mid]) if q_vec else 0.0
            if mode == "semantic":
                combined = sem if sem >= 0.08 else 0.0
            elif mode == "lexical":
                combined = score
            else:  # hybrid: lexical exactness + semantic meaning bridge
                combined = score + 3.0 * sem + 2.0 * coverage if (score > 0 or sem >= 0.12) else 0.0
            if combined <= 0:
                continue
            if len(q) > 2 and coverage <= 1 / 3 and sem < 0.5:
                continue  # no-answer gate: too little of the question matched
            eff = effective_importance(doc, now=now if now is not None else as_of)
            scored.append({**doc, "effective_importance": eff,
                           "lexical_score": round(score, 4), "semantic_score": sem,
                           "coverage": round(coverage, 3),
                           "score": round(combined * (0.85 + 0.3 * eff), 4)})
        hits = sorted(scored, key=lambda x: -x["score"])[:limit]
        if as_of is None and hits:  # recall refreshes decay clock (only live)
            # NOTE: importance is NOT inflated per recall anymore — that made
            # ranking order-dependent and flipped close results after a few
            # searches. last_accessed_at alone resets the decay half-life.
            for h in hits:
                self.db.execute("UPDATE memories SET access_count=access_count+1,last_accessed_at=? WHERE namespace=? AND id=?",
                                (now if now is not None else time.time(), namespace, h["id"]))
            self._commit()
        return hits


    def decay_report(self, namespace, now=None):
        now=now if now is not None else time.time()
        return sorted([{**m,"effective_importance":effective_importance(m,now)} for m in self.list(namespace,limit=100000)],
                      key=lambda x:x["effective_importance"])

    def prune(self, namespace, threshold=0.05, dry_run=True, now=None):
        weak=[m for m in self.decay_report(namespace,now) if m["effective_importance"]<threshold]
        if not dry_run:
            for m in weak: self.delete(namespace,m["id"],deleted_at=now)
        return {"dry_run":dry_run,"threshold":threshold,"pruned":[m["id"] for m in weak],"count":len(weak)}

    def export(self, namespace):
        versions=[dict(r) for r in self.db.execute(
            "SELECT memory_id,custom_id,content,metadata,importance,valid_from,valid_to FROM memory_versions WHERE namespace=? ORDER BY valid_from",(namespace,))]
        for v in versions: v["metadata"]=json.loads(v["metadata"])
        return {"format":"contextiva.portable.v1","exported_at":time.time(),"namespace":namespace,
                "memories":self.list(namespace,limit=100000),"versions":versions}

    def import_data(self, data, namespace=None, mode="merge"):
        if not isinstance(data,dict) or data.get("format") not in ("contextiva.portable.v1","evermind.portable.v1"):  # legacy export
            raise ValueError("unsupported format; expected contextiva.portable.v1")
        ns=namespace or data.get("namespace")
        if not ns: raise ValueError("namespace required")
        if mode=="replace":
            self.db.execute("DELETE FROM memories WHERE namespace=?",(ns,))
            self.db.execute("DELETE FROM memory_versions WHERE namespace=?",(ns,)); self.db.commit()
            self._invalidate(ns)
        elif mode!="merge": raise ValueError("mode must be merge or replace")
        n=0
        self._defer+=1
        try:
            for m in data.get("memories",[]):
                self.add(ns,m["content"],m.get("metadata"),m.get("custom_id") or m.get("id"),
                         importance=m.get("importance"),created_at=m.get("created_at")); n+=1
        finally:
            self._defer-=1; self.db.commit()
        # restore version history when present (portable time-travel)
        if data.get("versions"):
            self.db.execute("DELETE FROM memory_versions WHERE namespace=?",(ns,))
            idmap={ (m.get("custom_id") or m.get("id")): (self.db.execute(
                "SELECT id FROM memories WHERE namespace=? AND custom_id=?",(ns,m.get("custom_id") or m.get("id"))).fetchone() or [m.get("id")])[0]
                for m in data.get("memories",[])}
            for v in data["versions"]:
                mid=idmap.get(v.get("custom_id") or v.get("memory_id"), v.get("memory_id"))
                self.db.execute("INSERT INTO memory_versions(memory_id,namespace,custom_id,content,metadata,importance,valid_from,valid_to) VALUES(?,?,?,?,?,?,?,?)",
                    (mid,ns,v.get("custom_id"),v["content"],json.dumps(v.get("metadata") or {}),v.get("importance",0.5),v["valid_from"],v.get("valid_to")))
            self.db.commit()
        return {"namespace":ns,"imported":n,"mode":mode}

    def graph(self,namespace):
        ents,edges={},{}
        for m in self.list(namespace,limit=100000):
            g=extract_graph(m["content"])
            for e in g["entities"]: ents[e]=ents.get(e,0)+1
            for e in g["edges"]: edges[(e["subject"],e["relation"],e["object"])]=e
        return {"entities":[{"name":k,"mentions":v} for k,v in sorted(ents.items(),key=lambda x:-x[1])],"edges":list(edges.values())}
    def add_messages(self,namespace,messages,metadata=None):
        """Episode ingest (Mem0/Zep style): instant, no LLM cost; sentence facts, deduped."""
        out=[]; seen={m["content"].lower() for m in self.list(namespace,limit=100000)}
        self._defer+=1
        try:
         for msg in messages or []:
            text=msg.get("content","") if isinstance(msg,dict) else str(msg)
            for sent in re.split(r"(?<=[.!?])\s+",redact(text)):
                sent=sent.strip()
                if len(sent)>12 and sent.lower() not in seen:
                    out.append(self.add(namespace,sent,{**(metadata or {}),"source":"episode"})); seen.add(sent.lower())
        finally:
            self._defer-=1; self.db.commit()
        return {"added":len(out),"memories":out}
    def batch_add(self,namespace,items):
        self._defer+=1
        try:
            added=[self.add(namespace,i.get("content",""),i.get("metadata"),i.get("custom_id"),i.get("importance")) for i in items or []]
        finally:
            self._defer-=1; self.db.commit()
        return {"added":len(added)}
    def context(self,namespace,query="",limit=8):
        hits=self.search(namespace,query,limit) if query else self.list(namespace,limit)
        blocks=self.blocks(namespace)
        parts=[f"[{b['label']}] {b['content']}" for b in blocks]+[h["content"] for h in hits]
        return {"namespace":namespace,"context":"\n".join(parts),"memories":hits,"blocks":blocks}
    def blocks(self,namespace):
        return [dict(r) for r in self.db.execute("SELECT label,content,limit_chars,updated_at FROM blocks WHERE namespace=? ORDER BY label",(namespace,))]
    def set_block(self,namespace,label,content,limit_chars=2000):
        content=redact(content)[:int(limit_chars)]
        self.db.execute("INSERT INTO blocks VALUES(?,?,?,?,?) ON CONFLICT(namespace,label) DO UPDATE SET content=excluded.content,limit_chars=excluded.limit_chars,updated_at=excluded.updated_at",(namespace,label,content,int(limit_chars),time.time())); self.db.commit(); self._audit(namespace,"block",label)
        return {"label":label,"content":content,"limit_chars":int(limit_chars)}
    def history(self,namespace,mid):
        return [dict(r) for r in self.db.execute("SELECT content,valid_from,valid_to FROM memory_versions WHERE namespace=? AND memory_id=? ORDER BY valid_from",(namespace,mid))]
    def consolidate(self,namespace):
        """Dream/summary without LLM: top terms + recent + contradictions, stored as block."""
        p=self.profile(namespace); summary=f"{p['memory_count']} memories. Key topics: {', '.join(p['top_terms'][:8])}. Recent: {' | '.join(p['recent'][:3])}"
        self.set_block(namespace,"summary",summary,4000)
        return {"summary":summary,"contradictions":self.contradictions(namespace)}
    def add_feedback(self,namespace,mid,score,note=""):
        self.db.execute("INSERT INTO feedback VALUES(?,?,?,?,?)",(mid,namespace,float(score),note,time.time())); self.db.commit()
        if float(score)>0: self.db.execute("UPDATE memories SET importance=MIN(1.0,importance+0.05) WHERE namespace=? AND id=?",(namespace,mid)); self.db.commit()
        return {"ok":True}
    def audit_log(self,namespace,limit=50):
        return [dict(r) for r in self.db.execute("SELECT action,detail,at FROM audit WHERE namespace=? ORDER BY id DESC LIMIT ?",(namespace,limit))]
    def usage(self,namespace):
        docs=self.list(namespace,limit=100000); chars=sum(len(d["content"]) for d in docs)
        return {"memories":len(docs),"chars":chars,"est_tokens":chars//4,"pricing":"transparent: self-host $0, no meters, no cap","cost_usd":0}
    def profile(self, namespace):
        docs = self.list(namespace, limit=200)
        terms = Counter()
        for d in docs: terms.update(tokens(d["content"]))
        return {"namespace": namespace, "memory_count": len(docs),
                "top_terms": [t for t, _ in terms.most_common(15)],
                "recent": [d["content"][:160] for d in docs[:5]]}

    def join_waitlist(self,email,tool="",source="site"):
        email=(email or "").strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$",email): raise ValueError("valid email required")
        cur=self.db.execute("INSERT OR IGNORE INTO waitlist(email,tool,source,created_at) VALUES(?,?,?,?)",(email,(tool or "")[:80],(source or "site")[:40],time.time()))
        self._commit(); return {"ok":True,"joined":cur.rowcount>0,"already":cur.rowcount==0}
    def waitlist_count(self): return self.db.execute("SELECT COUNT(*) FROM waitlist").fetchone()[0]
    def create_api_key(self,namespace,label=""):
        raw="ctx_"+secrets.token_urlsafe(32)  # legacy evm_ keys still verify by hash
        self.db.execute("INSERT INTO api_keys(key_hash,namespace,label,created_at) VALUES(?,?,?,?)",(hashlib.sha256(raw.encode()).hexdigest(),namespace,(label or "")[:80],time.time())); self._commit()
        return {"api_key":raw,"namespace":namespace,"note":"shown once; store securely"}
    def namespace_for_key(self,raw):
        if not raw: return None
        r=self.db.execute("SELECT namespace FROM api_keys WHERE key_hash=? AND revoked_at IS NULL",(hashlib.sha256(raw.encode()).hexdigest(),)).fetchone()
        return r[0] if r else None
    def revoke_api_key(self,raw):
        cur=self.db.execute("UPDATE api_keys SET revoked_at=? WHERE key_hash=? AND revoked_at IS NULL",(time.time(),hashlib.sha256((raw or "").encode()).hexdigest())); self._commit(); return cur.rowcount>0

STORE = None
def store():
    global STORE
    if STORE is None: STORE = Store()
    return STORE

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _cors(self):
        # Local prototype: let the dashboard work from file:// or another
        # local port too. Tighten to your own origin before hosting.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._cors()
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def _send_static(self, name):
        # Serve only known website files from site/ (no path traversal).
        allowed = {"index.html", "pricing.html", "docs.html", "dashboard.html",
                   "login.html", "signup.html", "style.css",
                   # PWA (mobile app): shell, manifest, service worker, icons
                   "app.html", "manifest.webmanifest", "sw.js",
                   "icon-192.png", "icon-512.png", "icon-maskable-512.png"}
        if name not in allowed:
            return False
        path = os.path.join(os.path.dirname(__file__), "site", name)
        if not os.path.exists(path):
            return False
        body = open(path, "rb").read()
        ctype = {"css": "text/css; charset=utf-8",
                 "webmanifest": "application/manifest+json; charset=utf-8",
                 "js": "text/javascript; charset=utf-8",
                 "png": "image/png"}.get(name.rsplit(".", 1)[-1],
                                          "text/html; charset=utf-8")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self._cors()
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
        return True
    def _auth_ok(self):
        return not API_KEY or self.headers.get("Authorization") == f"Bearer {API_KEY}"
    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}
    def _route(self, method):
        parts = [unquote(p) for p in urlparse(self.path).path.split("/") if p]
        if method == "OPTIONS":
            self.send_response(204); self._cors()
            self.send_header("Content-Length", "0"); self.end_headers(); return
        if method == "GET" and parts == []:
            if self._send_static("index.html"): return
            return self._send(200, {"ok": True, "service": "Contextiva", "version": "0.3.0",
                "try": ["GET /health", "POST /v1/namespaces/user-1/memories", "POST /v1/namespaces/user-1/search"]})
        if method == "GET" and len(parts) == 1 and self._send_static(parts[0]):
            return
        if parts == ["health"]:
            return self._send(200, {"ok": True, "service": "Contextiva", "version": "0.3.0"})
        if parts == ["api","waitlist"] and method == "POST":
            try:
                d=self._body()
                if d.get("website"): return self._send(200,{"ok":True})  # honeypot
                return self._send(201, store().join_waitlist(d.get("email",""),d.get("tool",""),d.get("source","site")))
            except Exception as e: return self._send(400,{"error":str(e)})
        if parts == ["api","keys"] and method == "POST":
            if not self._auth_ok(): return self._send(401,{"error":"unauthorized"})
            d=self._body(); ns=(d.get("namespace") or "").strip()
            if not ns: return self._send(400,{"error":"namespace required"})
            return self._send(201, store().create_api_key(ns,d.get("label","")))
        if not self._auth_ok():
            # per-namespace API key: Bearer evm_... only for its namespace
            raw=(self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
            ns_ok=store().namespace_for_key(raw)
            if not (len(parts)>=3 and parts[:2]==["v1","namespaces"] and ns_ok==parts[2]):
                return self._send(401, {"error": "unauthorized"})
        # /v1/namespaces/{ns}/memories[/{id}] | /search | /profile
        if len(parts) >= 4 and parts[:2] == ["v1", "namespaces"]:
            ns, action = parts[2], parts[3]; s = store()
            try:
                if action == "memories" and method == "POST" and len(parts) == 4:
                    d = self._body()
                    return self._send(201, s.add(ns, d.get("content", ""), d.get("metadata"), d.get("custom_id"), d.get("importance"), d.get("created_at")))
                if action == "memories" and method == "GET" and len(parts) == 4:
                    return self._send(200, {"results": s.list(ns)})
                if action == "memories" and method == "DELETE" and len(parts) == 5:
                    ok = s.delete(ns, parts[4])
                    return self._send(200 if ok else 404, {"deleted": ok})
                if action == "search" and method == "POST":
                    d = self._body()
                    return self._send(200, {"results": s.search(ns, d.get("query", ""), int(d.get("limit", 5)), d.get("as_of"), d.get("now"), d.get("filters"), d.get("mode","hybrid"))})
                if action == "profile" and method == "GET":
                    return self._send(200, s.profile(ns))
                if action == "contradictions" and method == "GET":
                    return self._send(200, {"results": s.contradictions(ns)})
                if action == "export" and method == "GET":
                    return self._send(200, s.export(ns))
                if action == "import" and method == "POST":
                    d=self._body(); data=d.get("data",d)
                    return self._send(200, s.import_data(data, ns, d.get("mode","merge")))
                if action == "decay" and method == "GET":
                    return self._send(200, {"results": s.decay_report(ns)})
                if action == "graph" and method == "GET": return self._send(200, s.graph(ns))
                if action == "episodes" and method == "POST":
                    d=self._body(); return self._send(201, s.add_messages(ns,d.get("messages",[]),d.get("metadata")))
                if action == "batch" and method == "POST":
                    d=self._body(); return self._send(201, s.batch_add(ns,d.get("items",[])))
                if action == "context" and method == "POST":
                    d=self._body(); return self._send(200, s.context(ns,d.get("query",""),int(d.get("limit",8))))
                if action == "blocks" and method == "GET": return self._send(200, {"results":s.blocks(ns)})
                if action == "blocks" and method == "POST":
                    d=self._body(); return self._send(200, s.set_block(ns,d["label"],d.get("content",""),d.get("limit_chars",2000)))
                if action == "consolidate" and method == "POST": return self._send(200, s.consolidate(ns))
                if action == "usage" and method == "GET": return self._send(200, s.usage(ns))
                if action == "audit" and method == "GET": return self._send(200, {"results":s.audit_log(ns)})
                if action == "feedback" and method == "POST":
                    d=self._body(); return self._send(200, s.add_feedback(ns,d["memory_id"],d.get("score",1),d.get("note","")))
                if action == "memories" and method == "GET" and len(parts)==6 and parts[5]=="history":
                    return self._send(200, {"results":s.history(ns,parts[4])})
                if action == "memories" and method == "PATCH" and len(parts)==5:
                    d=self._body(); old=s.get(ns,parts[4])
                    if not old: return self._send(404,{"error":"not found"})
                    return self._send(200, s.add(ns,d.get("content",old["content"]),d.get("metadata",old["metadata"]),old.get("custom_id") or old["id"]))
                if action == "prune" and method == "POST":
                    d=self._body()
                    return self._send(200, s.prune(ns, float(d.get("threshold",0.05)), bool(d.get("dry_run",True)), d.get("now")))
            except json.JSONDecodeError:
                return self._send(400, {"error": "invalid JSON body — send e.g. {\"content\": \"...\"}"})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
        return self._send(404, {"error": "not found"})
    def do_OPTIONS(self): self._route("OPTIONS")
    def do_GET(self): self._route("GET")
    def do_POST(self): self._route("POST")
    def do_DELETE(self): self._route("DELETE")
    def do_PATCH(self): self._route("PATCH")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    print(f"Contextiva listening on http://127.0.0.1:{port}  db={DB_PATH}  (Ctrl+C to stop)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
