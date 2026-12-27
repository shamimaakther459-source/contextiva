"""Contextiva connector base — ingest prep only, no accounts/auth/spend.

A connector turns already-fetched source documents into memories:
chunk -> dedupe (stable custom_id from source+chunk hash) -> batch add.
Fetching from Notion/Drive/GitHub/Gmail needs the user's own OAuth/API key
and Shamima's explicit yes before any account is connected (see README.md).
Secrets are redacted again server-side on write.
"""
import hashlib, re

def chunk_text(text, size=800, overlap=100):
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    chunks, i = [], 0
    while i < len(text):
        chunks.append(text[i:i+size])
        if i + size >= len(text):
            break
        i += max(1, size - overlap)
    return chunks

def doc_custom_id(source, doc_id, idx):
    h = hashlib.sha256(f"{source}:{doc_id}:{idx}".encode()).hexdigest()[:16]
    return f"{source}-{h}"

class Connector:
    source = "generic"
    def __init__(self, client):
        """client: sdk.python.contextiva.Contextiva instance."""
        self.client = client
    def fetch(self):  # pragma: no cover - each source implements with user auth
        raise NotImplementedError("fetch needs user-connected account (Shamima yes first)")
    def ingest_documents(self, namespace, documents):
        """documents: [{id, title, text, url?}] already fetched -> memories."""
        items = []
        for doc in documents or []:
            for idx, chunk in enumerate(chunk_text(doc.get("text", ""))):
                items.append({
                    "content": chunk,
                    "custom_id": doc_custom_id(self.source, doc.get("id", doc.get("title", "")), idx),
                    "metadata": {"source": self.source, "doc_id": str(doc.get("id", "")),
                                 "title": doc.get("title", ""), "url": doc.get("url", ""),
                                 "chunk": idx}})
        if not items:
            return {"added": 0, "source": self.source}
        result = self.client.batch_add(namespace, items)
        return {"added": result.get("added", len(items)), "source": self.source, "chunks": len(items)}
    def sync(self, namespace):
        return self.ingest_documents(namespace, self.fetch())
