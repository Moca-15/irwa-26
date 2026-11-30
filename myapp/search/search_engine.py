import random
import numpy as np

from myapp.search.objects import Document
from myapp.search.algorithms import InvertedIndex, search_in_corpus
from myapp.search.objects import SearchResult, SearchResultList

def dummy_search(corpus: dict, search_id, num_results=20):
    """
    Just a demo method, that returns random <num_results> documents from the corpus
    :param corpus: the documents corpus
    :param search_id: the search id
    :param num_results: number of documents to return
    :return: a list of random documents from the corpus
    """
    res = []
    doc_ids = list(corpus.keys())
    docs_to_return = np.random.choice(doc_ids, size=num_results, replace=False)
    for doc_id in docs_to_return:
        doc = corpus[doc_id]
        res.append(Document(pid=doc.pid, title=doc.title, description=doc.description,
                            url="doc_details?pid={}&search_id={}&param2=2".format(doc.pid, search_id), ranking=random.random()))
    return res


class SearchEngine:
    """Class that implements the search engine logic ( adapted, no logic here )"""
    def __init__(self, corpus=None, method="custom"):
        self.corpus = None
        self.index = None
        self.method = method
        if corpus is not None:
            self.build_index(corpus)
    
    def build_index(self, corpus):
        self.corpus = corpus
        self.index = InvertedIndex(corpus)

    def fraise(e): raise e

    # retuns a list of search results fro a particular query. can be emputy. Already ordered by ranking
    def search(self, search_query, search_id=None, corpus=None, method=None, top_k=20):
        # print("Search query:", search_query)

        if corpus is not None and self.index is None: self.build_index(corpus)
        if self.index is None: raise RuntimeError("SearchEngine has no corpus. call build_index() first.")
        # assert self.index is not None or self.fraise( RuntimeError("SearchEngine has no corpus. call build_index() first."))

        query = (search_query or "").strip()
        if not query: return SearchResultList([], terms=terms, query=query)

        ranked, terms = search_in_corpus(self.index, query, method=method or self.method, top_k=top_k,)
            
        results = SearchResultList([ SearchResult(self.corpus[pid], float(score), rank, search_id) for rank, (pid, score) in enumerate(ranked, start=1) ], 
                                   total_matches=len(ranked))

        #metadata
        results.terms = terms
        results.query = query

        # results = search_in_corpus(search_query)
        return results

