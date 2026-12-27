#!/usr/bin/env python3
"""Contextiva honest local benchmark — reproducible, $0, no LLM judge.

Measures RETRIEVAL only (is the gold memory in top-k?), not answer quality.
Competitor headline numbers (LongMemEval/LoCoMo) measure LLM answers judged
by another LLM on long conversations — NOT comparable to this. Do not quote
these numbers against theirs as if same test.

Dataset: handcrafted memories + distractors, queries in categories:
exact / paraphrase / bangla / crosslingual / temporal / negative(no-answer)
Plus: portability user-test across AI client names (simulated clients:
export from one, import into each, recall — no live third-party API used),
and latency at 100 / 1,000 / 10,000 memories.

Run: python3 bench/benchmark.py [--json]
"""
import json, os, statistics, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import Store

# (id, content)
MEMORIES = [
    ("name", "The user's name is Rina Akter and she prefers to be called Rina."),
    ("city", "Rina lives in Chittagong near the port area."),
    ("shop", "Rina runs a small saree shop in Chittagong selling cotton sarees."),
    ("mother", "Her mother prefers affordable clothes and dislikes expensive brands."),
    ("father", "Her father is a retired school teacher who loves morning walks."),
    ("allergy", "Rina is allergic to peanuts and must avoid peanut oil."),
    ("food", "Rina is vegetarian and does not eat meat or fish."),
    ("budget", "The monthly marketing budget is 5000 taka."),
    ("goal", "Rina's goal is to earn 100000 taka per month from online sales."),
    ("deadline", "The product launch deadline is 15 January."),
    ("birthday", "Rina's birthday is on 3 March."),
    ("husband", "Rina's husband Karim works as a bank officer in Dhaka."),
    ("daughter", "Her daughter Nusrat is seven years old and studies in class two."),
    ("phone_pref", "Rina prefers WhatsApp messages over phone calls."),
    ("color", "Her favourite colour is deep green."),
    ("coffee", "Rina drinks tea in the morning and never drinks coffee."),
    ("delivery", "Customers in Dhaka get delivery within two days by courier."),
    ("supplier", "The main fabric supplier is located in Narayanganj."),
    ("price", "The best selling cotton saree costs 1250 taka."),
    ("discount", "Repeat customers receive a ten percent discount."),
    ("bangla_mother", "আমার মা লাল শাড়ি পছন্দ করেন।"),
    ("bangla_home", "আমাদের বাড়ি চট্টগ্রামে, বন্দরের কাছে।"),
    ("bangla_shop", "আমি অনলাইনে শাড়ি বিক্রি করি।"),
    ("roman_mother", "Amar amma sosta jama pochondo kore."),
    ("ai_tool", "Rina uses ChatGPT for captions and Gemini for story videos."),
    ("language", "Rina speaks Bangla at home and English with foreign customers."),
    ("sleep", "Rina usually sleeps after midnight and wakes at seven."),
    ("health", "Rina has asthma and keeps an inhaler in her bag."),
    ("education", "Rina completed her degree in accounting from a public university."),
    ("pet", "The family cat is named Mimi and sleeps on the balcony."),
]
# distractors: plausible, overlapping vocabulary, not gold for any query
DISTRACTORS = [
    "The neighbour runs a grocery store near the market.",
    "A customer asked about blue shirts yesterday.",
    "The courier company raised shipping prices this month.",
    "Karim's brother lives in Sylhet and works in a hospital.",
    "Nusrat's school will close for winter holidays.",
    "The shop next door sells expensive silk dresses.",
    "Tea prices increased in the local market this week.",
    "A supplier from Dhaka sent a new catalogue.",
    "The marketing team of a big brand spends lakhs monthly.",
    "Her cousin is allergic to dust and pollen.",
    "The balcony plants need watering every morning.",
    "Foreign customers sometimes pay by bank transfer.",
    "The university library opens at eight in the morning.",
    "Green vegetables are cheap this season.",
    "The bank officer approved a small loan application.",
    "আমার বাবা সকালে হাঁটতে পছন্দ করেন।",
    "ঢাকায় ডেলিভারি পেতে তিন দিন লাগে।",
    "The cat next door is black and very shy.",
    "She bought a red dress for her sister last Eid.",
    "Accounting software helps track monthly expenses.",
]

# (category, query, gold_id or None for no-answer)
QUERIES = [
    ("exact", "What is Rina's monthly marketing budget?", "budget"),
    ("exact", "When is the product launch deadline?", "deadline"),
    ("exact", "What is Rina allergic to?", "allergy"),
    ("exact", "How much does the best selling cotton saree cost?", "price"),
    ("exact", "Where is the main fabric supplier located?", "supplier"),
    ("exact", "What discount do repeat customers receive?", "discount"),
    ("exact", "When is Rina's birthday?", "birthday"),
    ("exact", "What is the family cat named?", "pet"),
    ("paraphrase", "mom cheap buy", "mother"),
    ("paraphrase", "What food must she avoid because of her health condition with nuts?", "allergy"),
    ("paraphrase", "spouse occupation", "husband"),
    ("paraphrase", "child school class", "daughter"),
    ("paraphrase", "monthly income target dream", "goal"),
    ("paraphrase", "morning drink habit", "coffee"),
    ("paraphrase", "preferred contact method instead of calls", "phone_pref"),
    ("paraphrase", "favourite color", "color"),
    ("paraphrase", "breathing illness medicine bag", "health"),
    ("paraphrase", "degree subject university", "education"),
    ("bangla", "আমার মা কোন রঙের শাড়ি পছন্দ করেন?", "bangla_mother"),
    ("bangla", "বাড়ি কোথায়?", "bangla_home"),
    ("bangla", "অনলাইনে কী বিক্রি করি?", "bangla_shop"),
    ("crosslingual", "amma ki pochondo kore", "roman_mother"),
    ("crosslingual", "mother red saree", "bangla_mother"),
    ("crosslingual", "মা সস্তা জামা", "roman_mother"),
    ("ai", "Which AI tools does Rina use for captions and videos?", "ai_tool"),
    ("ai", "ChatGPT Gemini use", "ai_tool"),
    ("negative", "What is Rina's passport number?", None),
    ("negative", "Which car does Rina drive to the office?", None),
    ("negative", "What is the wifi password of the shop?", None),
    ("negative", "How many employees work in the factory in Canada?", None),
]

AI_CLIENTS = ["ChatGPT", "Gemini", "Claude", "Grok", "DeepSeek", "Copilot",
              "Perplexity", "Cursor", "LangChain", "Codex", "OpenCode"]


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else 0.0


def accuracy(store, ns="bench"):
    cats = {}
    rows = []
    for cat, q, gold in QUERIES:
        hits = store.search(ns, q, limit=5)
        ids = [h["custom_id"] for h in hits]
        if gold is None:
            ok1 = ok5 = len(ids) == 0
            rank = None
        else:
            rank = ids.index(gold) + 1 if gold in ids else None
            ok1, ok5 = rank == 1, rank is not None
        c = cats.setdefault(cat, {"n": 0, "top1": 0, "top5": 0})
        c["n"] += 1; c["top1"] += ok1; c["top5"] += ok5
        rows.append({"cat": cat, "q": q, "gold": gold, "rank": rank, "top": ids[:3]})
    tot = {"n": sum(c["n"] for c in cats.values()),
           "top1": sum(c["top1"] for c in cats.values()),
           "top5": sum(c["top5"] for c in cats.values())}
    return cats, tot, rows


def portability(store):
    """Simulated user test: save in one AI client, recall in every other.
    Uses export/import (the portable format). No live third-party API."""
    data = store.export("bench")
    results = {}
    for client in AI_CLIENTS:
        ns = f"client-{client.lower()}"
        store.import_data(data, ns, mode="replace")
        hits = store.search(ns, "What shop does Rina run?", limit=3)
        results[client] = bool(hits and hits[0]["custom_id"] == "shop")
    return results


def latency(sizes=(100, 1000, 10000)):
    out = {}
    for n in sizes:
        with tempfile.TemporaryDirectory() as td:
            s = Store(os.path.join(td, "b.db"))
            topics = ["saree price", "delivery courier", "customer discount",
                      "mother preference", "budget taka", "supplier fabric",
                      "birthday March", "allergy peanut", "goal income", "tea morning"]
            add_ms = []
            t0 = time.perf_counter()
            for i in range(n):
                a = time.perf_counter()
                s.add("lat", f"Memory {i}: {topics[i % len(topics)]} note number {i} for user segment {i % 50}.",
                      custom_id=f"m{i}")
                add_ms.append((time.perf_counter() - a) * 1000)
            ingest_s = time.perf_counter() - t0
            search_ms = []
            for i in range(50):
                a = time.perf_counter()
                s.search("lat", topics[i % len(topics)], limit=5)
                search_ms.append((time.perf_counter() - a) * 1000)
            out[n] = {"ingest_total_s": round(ingest_s, 2),
                      "add_p50_ms": round(pct(add_ms, 50), 2),
                      "add_p95_ms": round(pct(add_ms, 95), 2),
                      "search_p50_ms": round(pct(search_ms, 50), 2),
                      "search_p95_ms": round(pct(search_ms, 95), 2),
                      "search_max_ms": round(max(search_ms), 2)}
    return out


def main():
    with tempfile.TemporaryDirectory() as td:
        s = Store(os.path.join(td, "bench.db"))
        for mid, content in MEMORIES:
            s.add("bench", content, custom_id=mid)
        for i, content in enumerate(DISTRACTORS):
            s.add("bench", content, custom_id=f"distractor{i}")
        cats, tot, rows = accuracy(s)
        port = portability(s)
    lat = latency()
    report = {"dataset": {"memories": len(MEMORIES), "distractors": len(DISTRACTORS),
                          "queries": len(QUERIES)},
              "accuracy_by_category": cats, "accuracy_total": tot,
              "failures": [r for r in rows if (r["gold"] and r["rank"] != 1) or (not r["gold"] and r["top"])],
              "portability_simulated_clients": port,
              "latency_local": lat}
    if "--json" in sys.argv:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print(f"Dataset: {len(MEMORIES)} memories + {len(DISTRACTORS)} distractors, {len(QUERIES)} queries")
    for cat, c in cats.items():
        print(f"  {cat:14s} top1 {c['top1']}/{c['n']}  top5 {c['top5']}/{c['n']}")
    print(f"  {'TOTAL':14s} top1 {tot['top1']}/{tot['n']} ({tot['top1']/tot['n']:.0%})  "
          f"top5 {tot['top5']}/{tot['n']} ({tot['top5']/tot['n']:.0%})")
    print("Failures (gold not #1 / negative returned hits):")
    for r in report["failures"]:
        print(f"  [{r['cat']}] {r['q']!r} gold={r['gold']} rank={r['rank']} top={r['top']}")
    print(f"Portability simulated clients: {sum(port.values())}/{len(port)} {port}")
    for n, l in lat.items():
        print(f"Latency @{n}: ingest {l['ingest_total_s']}s add p50 {l['add_p50_ms']}ms p95 {l['add_p95_ms']}ms | "
              f"search p50 {l['search_p50_ms']}ms p95 {l['search_p95_ms']}ms max {l['search_max_ms']}ms")


if __name__ == "__main__":
    main()
