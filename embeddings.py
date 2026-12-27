"""Contextiva local semantic embeddings — $0, stdlib only, no downloads.

Honest scope: this is NOT a neural embedding model. It is a deterministic
concept-vector embedder: tokens + multilingual synonym/concept expansion +
character trigrams, hashed into a sparse vector, compared by cosine.
It catches meaning-near matches lexical BM25 misses (mom~mother,
buy~purchase, মা~আম্মা, cheap~affordable) at zero cost and fully offline.
Swap-in point: replace embed() with a real local model later; the API
(sparse dict + cosine) stays the same.
"""
import hashlib, math, re

TOKEN_RE = re.compile(r"(?:[^\W_]|[̀-ͯঀ-৿])+", re.UNICODE)
DIM = 1024

# concept -> surface forms (English + Bangla + romanized Bangla)
CONCEPTS = {
    "mother": {"mother","mom","mum","mama","মা","আম্মা","আম্মু","amma","ma"},
    "father": {"father","dad","papa","বাবা","আব্বা","abba","baba"},
    "love": {"love","loves","like","likes","prefer","prefers","favourite","favorite","পছন্দ","ভালোবাসা","ভালো","pochondo"},
    "hate": {"hate","hates","dislike","avoid","অপছন্দ","ঘৃণা"},
    "buy": {"buy","buys","purchase","purchased","order","ordered","কিনতে","কিনেছে","কেনা","kina"},
    "sell": {"sell","sells","sold","sale","বিক্রি","বেচা"},
    "money": {"money","price","cost","budget","taka","dollar","টাকা","দাম","বাজেট","taka"},
    "cheap": {"cheap","affordable","low-cost","সস্তা","কমদামি","sosta"},
    "expensive": {"expensive","costly","premium","দামি","বেশিদাম"},
    "home": {"home","house","বাড়ি","বাসা","ঘর","bari","basha"},
    "live": {"live","lives","living","resides","located","থাকে","থাকেন","বসবাস"},
    "city": {"city","town","শহর","shohor"},
    "job": {"job","work","works","career","occupation","চাকরি","কাজ","chakri","kaj"},
    "business": {"business","company","shop","store","startup","ব্যবসা","দোকান","dokan","bebsha"},
    "customer": {"customer","client","buyer","user","ক্রেতা","কাস্টমার"},
    "food": {"food","eat","eats","meal","খাবার","খাওয়া","khabar"},
    "fast": {"fast","quick","quickly","rapid","দ্রুত","তাড়াতাড়ি"},
    "slow": {"slow","slowly","ধীরে","আস্তে"},
    "happy": {"happy","joy","glad","খুশি","আনন্দ","khushi"},
    "sad": {"sad","unhappy","cry","crying","দুঃখ","কান্না","কাঁদে"},
    "goal": {"goal","target","dream","aim","লক্ষ্য","স্বপ্ন","shopno"},
    "remember": {"remember","memory","recall","মনে","স্মৃতি","mone"},
    "name": {"name","named","called","নাম","nam"},
    "age": {"age","years","old","বয়স","বছর","bochor"},
    "phone": {"phone","mobile","call","ফোন","মোবাইল"},
    "delivery": {"delivery","deliver","shipping","ship","ডেলিভারি","পৌঁছানো"},
    "color_red": {"red","লাল","lal"},
    "color_blue": {"blue","নীল","nil"},
    "clothes": {"saree","shirt","dress","clothes","শাড়ি","জামা","পোশাক","shari"},
    "health": {"health","doctor","medicine","sick","অসুস্থ","ডাক্তার","ওষুধ"},
    "school": {"school","college","university","study","student","স্কুল","পড়াশোনা","ছাত্র"},
    "ai": {"ai","agent","agents","chatgpt","claude","gemini","grok","deepseek",
           "copilot","perplexity","cursor","langchain","codex","opencode","model","llm"},
    "important": {"important","urgent","critical","গুরুত্বপূর্ণ","জরুরি"},
    "spouse": {"husband","wife","spouse","partner","স্বামী","স্ত্রী","বর","বউ"},
    "child": {"child","children","daughter","son","kid","kids","মেয়ে","ছেলে","সন্তান","meye","chele"},
    "income": {"income","earn","earns","earning","salary","revenue","আয়","বেতন","রোজগার"},
    "allergy": {"allergic","allergy","allergies","peanut","peanuts","nut","nuts","অ্যালার্জি","বাদাম"},
    "diet": {"vegetarian","vegan","meat","fish","মাংস","মাছ","নিরামিষ"},
    "drink": {"drink","drinks","tea","coffee","চা","কফি"},
    "contact": {"contact","whatsapp","message","messages","call","calls","phone","mobile","মেসেজ","ফোন"},
    "breathing": {"asthma","inhaler","breathing","breath","শ্বাস","হাঁপানি"},
    "run_business": {"run","runs","operate","operates","own","owns","চালায়","চালাই"},
    "month": {"month","monthly","মাস","মাসে","mash"},
    "color": {"color","colour","রঙ","রং"},
    "green": {"green","সবুজ","shobuj"},
    "sibling": {"sister","brother","sibling","বোন","ভাই","bon","bhai"},
    "rent": {"rent","rental","ভাড়া","bhara"},
    "travel": {"travel","trip","journey","flight","ভ্রমণ","সফর"},
}
_TOKEN2CONCEPT = {}
for concept, forms in CONCEPTS.items():
    for f in forms:
        _TOKEN2CONCEPT[f] = concept

_NORMALIZE = {"favourite": "favorite", "colour": "color", "colours": "color",
              "organise": "organize", "organised": "organized"}

def stem(tok):
    """Light English stemmer (Bangla/roman tokens mostly unaffected)."""
    t = _NORMALIZE.get(tok, tok)
    if not t.isascii() or len(t) <= 3:
        return t
    if t.endswith("ies") and len(t) > 4:
        t = t[:-3] + "y"
    elif t.endswith("ing") and len(t) > 5:
        t = t[:-3]
        if len(t) > 3 and t[-1] == t[-2]:
            t = t[:-1]
    elif t.endswith("ed") and len(t) > 4:
        t = t[:-2]
    elif t.endswith(("sses", "xes", "zes", "ches", "shes")) and len(t) > 4:
        t = t[:-2]  # classes->class, boxes->box (but loves->love via -s below)
    elif t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t

def _tokens(text):
    return [stem(t.lower()) for t in TOKEN_RE.findall(text or "") if len(t) > 1]

for _f, _c in list(_TOKEN2CONCEPT.items()):
    _TOKEN2CONCEPT.setdefault(stem(_f), _c)

def concept_of(tok):
    return _TOKEN2CONCEPT.get(tok) or _TOKEN2CONCEPT.get(stem(tok))

def concepts_in(text):
    return {c for c in (concept_of(t) for t in _tokens(text)) if c}

def _idx(feature):
    return int(hashlib.md5(feature.encode()).hexdigest()[:8], 16) % DIM

def embed(text):
    """Return L2-normalized sparse vector {index: weight}."""
    vec = {}
    def add(feature, weight):
        i = _idx(feature)
        vec[i] = vec.get(i, 0.0) + weight
    for tok in _tokens(text):
        add("w:" + tok, 1.0)
        concept = _TOKEN2CONCEPT.get(tok)
        if concept:
            add("c:" + concept, 2.2)  # meaning bridge across surface forms
        if len(tok) >= 4:  # morphology/typo tolerance
            padded = "#" + tok + "#"
            for j in range(len(padded) - 2):
                add("g:" + padded[j:j+3], 0.25)
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {i: v / norm for i, v in vec.items()}

def cosine(a, b):
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    return round(sum(v * b.get(i, 0.0) for i, v in a.items()), 4)

def semantic_score(query, content):
    return cosine(embed(query), embed(content))
