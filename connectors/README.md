# Contextiva connectors (prep — nothing connected)

Status: ingest pipeline ready + tested offline. **No account connected, no
token requested, no spend.** Each live connection needs Shamima's explicit
yes + her own sign-in / secure-vault key. Never paste keys in chat.

| Connector | Auth needed (user's own) | Scope | Priority |
|---|---|---|---|
| Web (public URL) | none | user-supplied URL only | 1 |
| GitHub | fine-grained read-only token or public only | repos/issues/README | 2 |
| Notion | internal integration token, pages shared to it | read pages | 3 |
| Google Drive | Google OAuth | drive.readonly | 4 |
| Gmail | Google OAuth | gmail.readonly (sensitive) | 5 |

Pipeline: fetch → normalize `{id,title,text,url}` → chunk 800/100 overlap →
stable `custom_id` dedupe (re-sync updates, never duplicates) → batch add →
server-side secret redaction → hybrid search. Metadata keeps source/title/url
so every recalled memory can cite where it came from.

Code: `base.py` (chunk/dedupe/ingest), `sources.py` (normalizers + exact
auth/API notes per source).
