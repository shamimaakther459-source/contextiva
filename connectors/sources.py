"""Source connector stubs (prep). Each fetch() documents the exact user-auth
step needed; none runs without Shamima's yes + her own sign-in/key.
Normalizers below convert raw API payload shapes -> {id,title,text,url}
so ingest is testable offline with sample payloads.
"""
from base import Connector

class NotionConnector(Connector):
    source = "notion"
    # Needs: user's Notion integration token (internal integration, free),
    # pages shared with the integration. API: POST api.notion.com/v1/search,
    # GET /v1/blocks/{id}/children. Token via secure vault, never chat.
    @staticmethod
    def normalize(pages):
        out = []
        for p in pages or []:
            text = " ".join(b.get("plain_text", "") for b in p.get("blocks", []))
            out.append({"id": p.get("id", ""), "title": p.get("title", ""),
                        "text": text, "url": p.get("url", "")})
        return out

class GoogleDriveConnector(Connector):
    source = "gdrive"
    # Needs: user's Google OAuth (drive.readonly scope). API: drive/v3/files,
    # export Docs as text/plain. Sign-in by Shamima herself.
    @staticmethod
    def normalize(files):
        return [{"id": f.get("id", ""), "title": f.get("name", ""),
                 "text": f.get("text", ""), "url": f.get("webViewLink", "")}
                for f in files or []]

class GitHubConnector(Connector):
    source = "github"
    # Needs: user's GitHub token (read-only, fine-grained) or public repos only.
    # API: repos/{owner}/{repo}/contents, issues, README raw.
    @staticmethod
    def normalize(items):
        return [{"id": str(i.get("id", i.get("path", ""))),
                 "title": i.get("title", i.get("path", "")),
                 "text": i.get("body", i.get("content", "")),
                 "url": i.get("html_url", "")} for i in items or []]

class GmailConnector(Connector):
    source = "gmail"
    # Needs: user's Google OAuth (gmail.readonly). API: gmail/v1/users/me/messages.
    # Highest sensitivity: explicit per-account yes, redaction on, never send.
    @staticmethod
    def normalize(messages):
        return [{"id": m.get("id", ""), "title": m.get("subject", ""),
                 "text": m.get("snippet", "") + " " + m.get("body", ""),
                 "url": ""} for m in messages or []]

class WebConnector(Connector):
    source = "web"
    # No account: fetch public URL text only, respect robots/ToS, user-supplied URL.
    @staticmethod
    def normalize(pages):
        return [{"id": p.get("url", ""), "title": p.get("title", ""),
                 "text": p.get("text", ""), "url": p.get("url", "")}
                for p in pages or []]

CONNECTORS = {c.source: c for c in
              [NotionConnector, GoogleDriveConnector, GitHubConnector, GmailConnector, WebConnector]}
