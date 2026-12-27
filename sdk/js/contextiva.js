// Contextiva JS SDK — zero dependencies, uses global fetch (Node 18+ / browser).
//   import { Contextiva } from "./contextiva.js";
//   const em = new Contextiva("http://127.0.0.1:8765");
//   await em.add("user-1", "Rina loves red saree, budget 3000 taka");
//   const hits = await em.search("user-1", "what does Rina like to buy?");
export class Contextiva {
  constructor(baseUrl = "http://127.0.0.1:8765", apiKey = null) {
    this.base = baseUrl.replace(/\/$/, "");
    this.apiKey = apiKey;
  }
  async _call(method, path, body) {
    const res = await fetch(this.base + path, {
      method,
      headers: { "Content-Type": "application/json",
                 ...(this.apiKey ? { Authorization: `Bearer ${this.apiKey}` } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(`Contextiva ${res.status}: ${JSON.stringify(data)}`);
    return data;
  }
  _ns(ns, action = "") { return `/v1/namespaces/${encodeURIComponent(ns)}/${action}`; }
  health() { return this._call("GET", "/health"); }
  add(namespace, content, opts = {}) {
    return this._call("POST", this._ns(namespace, "memories"), { content, ...opts });
  }
  addMessages(namespace, messages, metadata) {
    return this._call("POST", this._ns(namespace, "episodes"), { messages, metadata });
  }
  batchAdd(namespace, items) { return this._call("POST", this._ns(namespace, "batch"), { items }); }
  async search(namespace, query, opts = {}) {
    const { limit = 5, mode = "hybrid", filters, as_of } = opts;
    return (await this._call("POST", this._ns(namespace, "search"),
      { query, limit, mode, filters, as_of })).results;
  }
  context(namespace, query = "", limit = 8) {
    return this._call("POST", this._ns(namespace, "context"), { query, limit });
  }
  profile(namespace) { return this._call("GET", this._ns(namespace, "profile")); }
  async list(namespace) { return (await this._call("GET", this._ns(namespace, "memories"))).results; }
  delete(namespace, memoryId) {
    return this._call("DELETE", this._ns(namespace, `memories/${encodeURIComponent(memoryId)}`));
  }
  async contradictions(namespace) {
    return (await this._call("GET", this._ns(namespace, "contradictions"))).results;
  }
  graph(namespace) { return this._call("GET", this._ns(namespace, "graph")); }
  exportData(namespace) { return this._call("GET", this._ns(namespace, "export")); }
  importData(namespace, data, mode = "merge") {
    return this._call("POST", this._ns(namespace, "import"), { data, mode });
  }
  usage(namespace) { return this._call("GET", this._ns(namespace, "usage")); }
}
export default Contextiva;
export const Evermind = Contextiva; // legacy alias (formerly Evermind)
