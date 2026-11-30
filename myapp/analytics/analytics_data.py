import json
import random
import altair as alt
import pandas as pd

import uuid
from collections import Counter, defaultdict
from datetime import datetime

# CTR click through rate

# https://www.geeksforgeeks.org/dbms/star-schema-in-data-warehouse-modeling/
# https://www.nickseal.com/articles/star-schemas-explained
# https://datavidhya.com/learn/data-modeling/dimensional-modeling-basics/star-schema/

"""
If i understand right this layer stores data about the usrs (what they search for | what they click | who are they | behaviour over time)
Following a star schema, AI helped reason whic facts and dimensions are the most relevant
"""
class AnalyticsData:
    """
    An in memory persistence object.
    Declare more variables to hold analytics tables.
    """
    """
    In-memory analytics store (star schema).
      Dimensions : sessions, visitors, queries
      Facts      : requests, clicks
    """
    SESSION_TIMEOUT_SECONDS = 30 * 60 # start new on 30 min of inactivity

    # Example of statistics table
    # fact_clicks = dict([])

    def __init__(self):
        # dimensions: store the descriptive content around each fact (who, what, when, where..)
        self.sessions = {}   # container of events.
        self.visitors = {}

        self.queries = {}    # run on every search (the others are run right before every request)

        # facts  (events): each row is a thing that happened
        self.requests = []
        self.clicks = []
        self._clicks_by_id = {}

        # used by /stats, cant delelte
        self.fact_clicks = Counter() # fact_clicks is a dictionary with the click counters: key = doc id | value = click counter
        # current request context (set by before_request hook)
        self.current_session_id = None
        self.current_visitor_id = None

    # setters
    def set_current_context(self, session_id, visitor_id):
        self.current_session_id = session_id
        self.current_visitor_id = visitor_id


    # helpers
    @staticmethod
    def _now():
        return datetime.now()

    def _new_id(self):
        return uuid.uuid4().hex[:10]


    # dimension building
    def get_or_create_session(self, session_id, visitor_id): 
        now = self._now()
        existing = self.sessions.get(session_id)
        if existing is None or (now - existing["last_activity"]).total_seconds() > self.SESSION_TIMEOUT_SECONDS:
            # start a NEW physical session
            session_id = self._new_id()
            self.sessions[session_id] = {
                "session_id": session_id,
                "visitor_id": visitor_id,
                "start_time": now,
                "last_activity": now,
                "query_count": 0,
                "click_count": 0,
                "request_count": 0,
            }
        else:
            existing["last_activity"] = now
        return session_id, self.sessions[session_id]
    
    def get_or_create_visitor(self, ip, agent):
        browser = (agent.get("browser") or {}).get("name") or "unknown" # es raro pro si no a vegades peta
        os_name = (agent.get("os") or {}).get("name") or "unknown"
        platform = (agent.get("platform") or {}).get("name") or "unknown"
        device = "mobile" if any(
            tok in platform.lower() for tok in ("android", "ios", "iphone")
        ) else "desktop"

        vid = f"{ip}|{browser}|{os_name}|{device}"
        if vid not in self.visitors:
            self.visitors[vid] = {
                "visitor_id": vid,
                "ip": ip,
                "browser": browser,
                "os": os_name,
                "device": device,
                "first_seen": self._now(),
                "last_seen": self._now(),
            }
        self.visitors[vid]["last_seen"] = self._now()
        return vid


     # so the query can be linked tot he session it belongs to 
    def save_query_terms(self, terms, session_id=None, visitor_id=None): 
        qid = self._new_id()
        now = self._now()
        self.queries[qid] = {
            "query_id": qid,
            "session_id": session_id,
            "visitor_id": visitor_id,
            "query_text": terms,
            "num_terms": len(terms.split()),
            "timestamp": now,
            "num_results": 0,
            "results_clicked": 0,
        }
        if session_id in self.sessions:
            self.sessions[session_id]["query_count"] += 1
        return qid



    # facts 
    def log_request(self, session_id, visitor_id, path, method, status_code):
        now = self._now()
        self.requests.append({
            "request_id": len(self.requests) + 1,
            "session_id": session_id,
            "visitor_id": visitor_id,
            "timestamp": now,
            "path": path,
            "method": method,
            "status_code": status_code,
            "hour": now.hour,
            "day_of_week": now.strftime("%A"),
        })
        if session_id in self.sessions:
            self.sessions[session_id]["request_count"] += 1

   
    def log_results(self, query_id, results):
        if query_id in self.queries:
            self.queries[query_id]["num_results"] = len(results)

    def log_click(self, pid, query_id, rank, session_id, visitor_id):
        click_id = len(self.clicks) + 1
        now = self._now()
        rec = {
            "click_id": click_id,
            "session_id": session_id,
            "visitor_id": visitor_id,
            "pid": pid,
            "query_id": query_id,
            "rank": rank,
            "timestamp": now,
            "hour": now.hour,
            "dwell_time": None,
        }
        self.clicks.append(rec)
        self._clicks_by_id[click_id] = rec
        self.fact_clicks[pid] += 1

        if session_id in self.sessions:
            self.sessions[session_id]["click_count"] += 1
        if query_id in self.queries:
            self.queries[query_id]["results_clicked"] += 1
        return click_id

    def record_dwell(self, click_id, dwell_seconds):
        if click_id in self._clicks_by_id:
            self._clicks_by_id[click_id]["dwell_time"] = float(dwell_seconds)

    # kpis (key perfornamce indicator)
    def get_summary(self):
        impressions = sum(q["num_results"] for q in self.queries.values())
        clicked_with_dwell = [c["dwell_time"] for c in self.clicks if c["dwell_time"] is not None]
        avg_dwell = sum(clicked_with_dwell) / len(clicked_with_dwell) if clicked_with_dwell else 0.0
        avg_rank = sum(c["rank"] for c in self.clicks) / len(self.clicks) if self.clicks else 0.0
        return {
            "total_requests": len(self.requests),
            "total_sessions": len(self.sessions),
            "total_visitors": len(self.visitors),
            "total_queries": len(self.queries),
            "total_clicks": len(self.clicks),
            "unique_documents_clicked": len(self.fact_clicks),
            "ctr": (len(self.clicks) / impressions) if impressions else 0.0,
            "avg_click_rank": avg_rank,
            "avg_dwell_seconds": avg_dwell,
        }

    # AI
    def get_tables(self, corpus, limit=20):
        """Pre-formatted lists for the dashboard tables (dimensions + facts)."""
        # Recent queries (dimension)
        recent_queries = sorted(self.queries.values(),
                                key=lambda q: q["timestamp"], reverse=True)[:limit]

        # Recent clicks (fact) with resolved title and query text
        recent_clicks = []
        for c in sorted(self.clicks, key=lambda c: c["timestamp"], reverse=True)[:limit]:
            doc = corpus.get(c["pid"])
            q = self.queries.get(c["query_id"], {})
            recent_clicks.append({
                **c,
                "title": doc.title if doc else c["pid"],
                "query_text": q.get("query_text", "—"),
            })

        # Sessions (dimension)
        sessions = sorted(self.sessions.values(),
                        key=lambda s: s["start_time"], reverse=True)[:limit]

        # Visitors (dimension)
        visitors = sorted(self.visitors.values(),
                        key=lambda v: v["last_seen"], reverse=True)[:limit]

        # Aggregations on requests (fact)
        path_counts = Counter(r["path"] for r in self.requests).most_common(20)
        status_counts = Counter(r["status_code"] for r in self.requests).most_common()
        method_counts = Counter(r["method"] for r in self.requests).most_common()

        # Distribution of query length (assignment: "number of terms")
        terms_distribution = sorted(
            Counter(q["num_terms"] for q in self.queries.values()).items()
        )

        return {
            "recent_queries": recent_queries,
            "recent_clicks": recent_clicks,
            "sessions": sessions,
            "visitors": visitors,
            "path_counts": path_counts,
            "status_counts": status_counts,
            "method_counts": method_counts,
            "terms_distribution": terms_distribution,
        }

    #altair charts
    # AI (idk how this works, i dont know how to do frikin plots & shit here, and i want it to look nice so)
    def _chart(self, chart_id, title, chart):
        return {"id": chart_id, "title": title, "spec": chart.to_dict()}
    
    def get_charts(self, corpus):
        charts = []

        # 1) Queries over time (hourly)
        if self.queries:
            df = pd.DataFrame([
                {"hour": q["timestamp"].replace(minute=0, second=0, microsecond=0)}
                for q in self.queries.values()
            ])
            grouped = df.groupby("hour").size().reset_index(name="queries")
            chart = alt.Chart(grouped).mark_line(point=True).encode(
                x=alt.X("hour:T", title="Time"),
                y=alt.Y("queries:Q", title="Queries"),
            ).properties(title="Queries over time", width=650, height=280)
            charts.append(self._chart("chart_queries_time", "Queries over time", chart))

        # 2) Top queries
        if self.queries:
            counts = Counter(q["query_text"] for q in self.queries.values()).most_common(10)
            if counts:
                df = pd.DataFrame(counts, columns=["query", "count"])
                chart = alt.Chart(df).mark_bar().encode(
                    x=alt.X("count:Q", title="Times searched"),
                    y=alt.Y("query:N", sort="-x", title=None),
                ).properties(title="Top 10 queries", width=650, height=300)
                charts.append(self._chart("chart_top_queries", "Top 10 queries", chart))

        # 3) Top clicked products
        if self.fact_clicks:
            rows = []
            for pid, cnt in self.fact_clicks.most_common(10):
                doc = corpus.get(pid)
                rows.append({"title": (doc.title[:45] if doc else pid), "count": cnt})
            df = pd.DataFrame(rows)
            chart = alt.Chart(df).mark_bar().encode(
                x=alt.X("count:Q", title="Clicks"),
                y=alt.Y("title:N", sort="-x", title=None),
            ).properties(title="Top 10 clicked products", width=650, height=300)
            charts.append(self._chart("chart_top_clicked", "Top clicked products", chart))

        # 4) Clicks per rank position
        if self.clicks:
            df = pd.DataFrame([{"rank": c["rank"]} for c in self.clicks])
            grouped = df.groupby("rank").size().reset_index(name="clicks")
            chart = alt.Chart(grouped).mark_bar().encode(
                x=alt.X("rank:O", title="Rank position on results page"),
                y=alt.Y("clicks:Q", title="Clicks"),
            ).properties(title="Clicks per rank position", width=650, height=260)
            charts.append(self._chart("chart_clicks_rank", "Clicks per rank", chart))

        # 5) Average dwell time per document ( Dwell time = (timestamp of the next request from the same session) − (timestamp of the click that opened the document) [ how long a user stayed in the pge])
        dwell = [c for c in self.clicks if c["dwell_time"] is not None]
        if dwell:
            rows = []
            for c in dwell:
                doc = corpus.get(c["pid"])
                rows.append({
                    "title": (doc.title[:40] if doc else c["pid"]),
                    "dwell": c["dwell_time"],
                })
            df = pd.DataFrame(rows).groupby("title")["dwell"].mean().reset_index()
            df = df.sort_values("dwell", ascending=False).head(10)
            chart = alt.Chart(df).mark_bar().encode(
                x=alt.X("dwell:Q", title="Avg dwell (s)"),
                y=alt.Y("title:N", sort="-x", title=None),
            ).properties(title="Average dwell time (seconds)", width=650, height=280)
            charts.append(self._chart("chart_dwell", "Average dwell time", chart))

        # 6) Browser distribution
        if self.visitors:
            counts = Counter(v["browser"] for v in self.visitors.values()).most_common()
            df = pd.DataFrame(counts, columns=["browser", "count"])
            chart = alt.Chart(df).mark_arc().encode(
                theta="count:Q",
                color=alt.Color("browser:N", title="Browser"),
            ).properties(title="Visitors by browser", width=350, height=300)
            charts.append(self._chart("chart_browser", "Visitors by browser", chart))

        # 7) Device distribution
        if self.visitors:
            counts = Counter(v["device"] for v in self.visitors.values()).most_common()
            df = pd.DataFrame(counts, columns=["device", "count"])
            chart = alt.Chart(df).mark_arc().encode(
                theta="count:Q",
                color=alt.Color("device:N", title="Device"),
            ).properties(title="Visitors by device", width=350, height=300)
            charts.append(self._chart("chart_device", "Visitors by device", chart))

        # 8) Hour-of-day activity
        if self.requests:
            df = pd.DataFrame([{"hour": r["hour"]} for r in self.requests])
            grouped = df.groupby("hour").size().reset_index(name="requests")
            chart = alt.Chart(grouped).mark_bar().encode(
                x=alt.X("hour:O", title="Hour of day"),
                y=alt.Y("requests:Q", title="Requests"),
            ).properties(title="Activity by hour of day", width=650, height=240)
            charts.append(self._chart("chart_hour", "Activity by hour", chart))

        return charts
    # end AI

    # old stuff
    # def save_query_terms(self, terms: str) -> int:
    #     print(self)
    #     return random.randint(0, 100000)
    
    def plot_number_of_views(self):
        # Prepare data
        data = [{'Document ID': doc_id, 'Number of Views': count} for doc_id, count in self.fact_clicks.items()]
        df = pd.DataFrame(data)
        # Create Altair chart
        chart = alt.Chart(df).mark_bar().encode(
            x='Document ID',
            y='Number of Views'
        ).properties(
            title='Number of Views per Document'
        )
        # Render the chart to HTML
        return chart.to_html()
    


class ClickedDoc:
    def __init__(self, doc_id, description, counter):
        self.doc_id = doc_id
        self.description = description
        self.counter = counter

    def to_json(self):
        return self.__dict__

    def __str__(self):
        """
        Print the object content as a JSON string
        """
        return json.dumps(self)
