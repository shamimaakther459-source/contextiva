# Contextiva Quickstart (5 minutes)

Contextiva gives your AI app permanent, portable memory. Change AI, keep your memory.

## 1. Run it ($0, self-hosted)
```sh
python3 app.py   # http://127.0.0.1:8765
```

## 2. Save a memory
```sh
curl -X POST localhost:8765/v1/namespaces/user-1/memories \
  -H 'Content-Type: application/json' \
  -d '{"content":"Rina runs a saree shop in Dhaka and prefers Bangla replies"}'
```

## 3. Recall it (any model/agent)
```sh
curl -X POST localhost:8765/v1/namespaces/user-1/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"what shop does Rina run?"}'
```

## 4. Profile, list, delete
```sh
curl localhost:8765/v1/namespaces/user-1/profile
curl localhost:8765/v1/namespaces/user-1/memories
curl -X DELETE localhost:8765/v1/namespaces/user-1/memories/{id}
```

Namespaces isolate users/agents/projects. Optional auth:
`CONTEXTIVA_API_KEY=secret python3 app.py`, then `Authorization: Bearer secret`.

Next: SDKs (Python/JS), MCP server, semantic search, export/import portability.
