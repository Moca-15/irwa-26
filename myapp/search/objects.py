from pydantic import BaseModel, field_validator
from typing import Optional, List, Dict, Any
from datetime import datetime
import re


class Document(BaseModel):
    _id: str
    pid: str
    title: str
    description: Optional[str] = None
    brand: Optional[str] = None
    category: Optional[str] = None
    sub_category: Optional[str] = None
    product_details: Optional[Dict[str, Any]] = None
    seller: Optional[str] = None
    out_of_stock: bool = False
    selling_price: Optional[float] = None
    discount: Optional[float] = None
    actual_price: Optional[float] = None
    average_rating: Optional[float] = None
    url: Optional[str] = None
    images: Optional[List[str]] = None

    def to_json(self):
        return self.model_dump_json()

    # --- Validators ---

    @field_validator("selling_price", "actual_price", mode="before")
    def parse_price(cls, v):
        if v is None:
            return None
        if isinstance(v, str):
            v = v.strip().replace(",", "")
            if v == "":
                return None
            try:
                return float(v)
            except ValueError:
                return None
        return v

    @field_validator("average_rating", mode="before")
    def parse_rating(cls, v):
        if v is None:
            return None
        if isinstance(v, str):
            v = v.strip()
            if v == "":
                return None
            try:
                return float(v)
            except ValueError:
                return None
        return v

    @field_validator("discount", mode="before")
    def parse_discount(cls, v):
        if v is None:
            return None
        if isinstance(v, str):
            match = re.search(r"(\d+(?:\.\d+)?)", v.replace(",", ""))
            if match:
                return float(match.group(1))
            return None
        return v

    @field_validator("product_details", mode="before")
    def normalize_product_details(cls, v):
        if isinstance(v, list):
            merged = {}
            for item in v:
                if isinstance(item, dict):
                    merged.update(item)
            return merged
        return v

    def __str__(self) -> str:
        return self.model_dump_json(indent=2)


class SearchResult:
    """One row of the results page (wraps a Document + ranking metadata)."""

    def __init__(self, doc: Document, score: float, rank: int, search_id: str):
        self.pid = doc.pid
        self.title = doc.title
        self.description = doc.description
        self.brand = doc.brand
        self.category = doc.category
        self.sub_category = doc.sub_category
        self.seller = doc.seller
        self.out_of_stock = doc.out_of_stock
        self.selling_price = doc.selling_price
        self.actual_price = doc.actual_price
        self.discount = doc.discount
        self.average_rating = doc.average_rating
        self.url = doc.url # original website url
        self.ranking = score
        self.rank = rank
        self.search_id = search_id
        # internal link used by the results template
        self.detail_url = (f"/doc_details?pid={doc.pid}&search_id={search_id}&rank={rank}")

        def to_json(self) -> Dict[str, Any]:
            return {k: v for k, v in self.__dict__.items()}

        def __repr__(self) -> str:
            return f"SearchResult(pid={self.pid}, rank={self.rank}, score={self.ranking:.4f})"


class StatsDocument(BaseModel):
    """
    Original corpus data as an object
    """
    pid: str
    title: str
    description: Optional[str] = None
    url: Optional[str] = None
    count: Optional[int] = None

    def __str__(self) -> str:
        return self.model_dump_json(indent=2)
    
    def to_json(self):
        return self.model_dump_json()


class ResultItem(BaseModel):
    pid: str
    title: str
    description: Optional[str] = None
    url: Optional[str] = None
    ranking: Optional[float] = None

    def __str__(self) -> str:
        return self.model_dump_json(indent=2)
    
    def to_json(self):
        return self.model_dump_json()


class SearchResultList(list):
    def __init__(self, *args, terms=None, total_matches=0, query=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.terms = terms or []
        self.query = query
        self.total_matches = total_matches