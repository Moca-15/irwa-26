def search_in_corpus(query):
    # 1. create create_tfidf_index

    # 2. apply ranking
    return ""

# the pipeline copied basically from what "we" did up until now

import math
import re
from collections import Counter, defaultdict
import nltk
from nltk.corpus import stopwords
from nltk.stem import PorterStemmer

nltk.download("stopwords", quiet=True)
STOPWORDS = set(stopwords.words("english"))
STEMMER = PorterStemmer()


DOMAIN_STOPWORDS = set()



def tokenize(text):
    if not text: return []
    return re.findall(r"[a-z0-9]+", str(text).lower())

def remove_stopwords(tokens):
    return [t for t in tokens if t not in STOPWORDS and t not in DOMAIN_STOPWORDS]

def stem_tokens(tokens):
    return [STEMMER.stem(t) for t in tokens]

def preprocess_text(text):
    return stem_tokens(remove_stopwords(tokenize(text)))

# side note: I would have done all in 1 funct, this is so much unnecessary overhead, I just did lilke this now to save time and for consistency with the rest of the project
def better_preprocess_text(text):
    if not text: return []
    return [STEMMER.stem(t) for t in re.findall(r"[a-z0-9]+", str(text).lower()) if t not in STOPWORDS and t not in DOMAIN_STOPWORDS]


# this is also copied from part 1 
def product_details_to_text(details):
    if not details: return ""
    # only addition: also accepts dict (original only accepts list of dicts) jic no està de mes
    if isinstance(details, dict):  return " ".join(f"{k} {v}" for k, v in details.items())
    parts = []
    for item in details:
        if isinstance(item, dict):
            for key, value in item.items():
                parts.append(f"{key} {value}")
        else:
            parts.append(str(item))
    return " ".join(parts)



#################### INDEXING & RANKING ####################

#same sh*t than part 2 but nicely wrapped in a beautiful class bc dis is piton :3
class InvertedIndex:
    def __init__(self, corpus):
        self.corpus = corpus
        self.index = defaultdict(dict)   # term -> {pid: tf}
        self.doc_len = {}
        self.doc_tokens = {}
        self.title_terms = {}
        self.numeric = {}
        self.N = len(corpus)
        self._build()
        self.avgdl = sum(self.doc_len.values()) / max(1, self.N)

    def _build(self):
        for pid, doc in self.corpus.items():
            title_t = preprocess_text(doc.title)
            tokens = (
                title_t
                + preprocess_text(doc.description)
                + preprocess_text(product_details_to_text(doc.product_details))
            )
            for term, cnt in Counter(tokens).items():
                self.index[term][pid] = cnt
            self.doc_len[pid] = len(tokens)
            self.doc_tokens[pid] = tokens
            self.title_terms[pid] = set(title_t)
            self.numeric[pid] = {
                "rating": doc.average_rating,
                "discount": doc.discount,
                "price": doc.selling_price,
                "out_of_stock": bool(doc.out_of_stock),
            }

    # form part 2
    def search_and(self, query):
        terms = list(dict.fromkeys(preprocess_text(query)))
        if not terms: return [], terms
        postings = [set(self.index.get(t, {}).keys()) for t in terms]
        if any(not p for p in postings): return [], terms
        return list(set.intersection(*postings)), terms

    ''' 
    def search_or(self, query):
        terms = list(dict.fromkeys(preprocess_text(query)))
        terms = [t for t in terms if t in self.index]
        if not terms:
            return [], []
        matches = set()
        for t in terms:
            matches.update(self.index[t].keys())
        return list(matches), terms
    ''' # srry I almost added something of my own...

    """ 
    def rank_tfidf(self, query):
    matches, terms = self.search_and(query)
    if not matches:
        return [], terms
    idf = lambda t: math.log(self.N / len(self.index[t])) if self.index.get(t) else 0.0
    q_tf = Counter(preprocess_text(query))
    q_w = {t: c * idf(t) for t, c in q_tf.items() if t in self.index}
    q_norm = math.sqrt(sum(w*w for w in q_w.values())) or 1.0
    scores = {}
    for pid in matches:
        dot = sum(w * (1 + math.log(self.index[t][pid])) * idf(t) for t, w in q_w.items())
        scores[pid] = dot / (q_norm * self._doc_tfidf_norm(pid))
    return sorted(scores.items(), key=lambda x: (-x[1], x[0])), terms
    """ # jic, not gonna use this

    # BM25 from part 3  
    def bm25_idf(self, term):
        df = len(self.index.get(term, {}))
        return math.log(1 + (self.N - df + 0.5) / (df + 0.5)) if df else 0.0

    def bm25_scores(self, terms, matches, k1=1.2, b=0.75):
        scores = {}
        for pid in matches:
            norm = k1 * (1 - b + b * self.doc_len[pid] / self.avgdl)
            s = 0.0
            for t in terms:
                tf = self.index[t][pid]
                s += self.bm25_idf(t) * tf * (k1 + 1) / (tf + norm)
            scores[pid] = s
        return scores




def rank_bm25(index:InvertedIndex, query):
    matches, terms = index.search_and(query)
    if not matches:
        return [], terms
    scores = index.bm25_scores(terms, matches)
    ranked = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    return ranked, terms

# Custom score from part 3 I guess si toca toca
CUSTOM_WEIGHTS = {"text": 0.60, "title": 0.20, "rating": 0.15, "discount": 0.05}
OUT_OF_STOCK_FACTOR = 0.5

def rank_custom(index:InvertedIndex, query, weights=None):
    w = weights or CUSTOM_WEIGHTS
    matches, terms = index.search_and(query)
    if not matches:
        return [], terms
    bm = index.bm25_scores(terms, matches)
    bm_max = max(bm.values()) or 1.0
    # això estava a fora, ara està aquí pk no pot estar suelto
    ratings = [v["rating"] for v in index.numeric.values() if v["rating"] is not None]
    mean_rating = sum(ratings) / len(ratings) if ratings else 3.0 # ? random but ok

    scores = {}
    for pid in matches:
        meta = index.numeric[pid]
        title_cov = sum(t in index.title_terms[pid] for t in terms) / len(terms)
        rating = meta["rating"] if meta["rating"] is not None else mean_rating
        discount = meta["discount"] if meta["discount"] is not None else 0.0
        s = (w["text"] * bm[pid] / bm_max
            + w["title"] * title_cov
            + w["rating"] * rating / 5.0
            + w["discount"] * min(discount, 100.0) / 100.0)
        scores[pid] = s * (OUT_OF_STOCK_FACTOR if meta["out_of_stock"] else 1.0)
    # a si i això també, ara tb volem reotrnar els terms
    ranked = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    return ranked, terms

"""
def rank_bm25_or(index:InvertedIndex, query):
    matches, terms = index.search_or(query)
    if not matches:
        return [], terms
    scores = index.bm25_scores(terms, matches)
    ranked = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    return ranked, terms
""" # ja ho he escrit, ho deixo per si cal fallback :)

# returns a list of (pid, score), best first.
# i wanted to try AND with the chosen ranked and fallback to OR + BM25 to provent empty page but not implemented
def search_in_corpus(index: InvertedIndex, query, method: str = "custom", top_k: int = None):

    ranked, terms = rank_bm25(index, query) if method == "bm25" else rank_custom(index, query)
    # if not ranked: ranked = rank_bm25_or(index, query) 
    if top_k: return ranked[:top_k], terms
    return  ranked, terms