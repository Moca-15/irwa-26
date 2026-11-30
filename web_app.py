import os
import time
import uuid
from json import JSONEncoder

import httpagentparser  # for getting the user agent as json
from flask import Flask, render_template, session, g # g is used to store session data
from flask import request
from flask import redirect # to go back to the prev pg

from myapp.analytics.analytics_data import AnalyticsData, ClickedDoc
from myapp.search.load_corpus import load_corpus
from myapp.search.objects import Document, StatsDocument
from myapp.search.search_engine import SearchEngine
from myapp.generation.rag import RAGGenerator
from dotenv import load_dotenv
load_dotenv()  # take environment variables from .env

# https://www.geeksforgeeks.org/python/when-should-flask-g-be-used/

 
# *** for using method to_json in objects ***
def _default(self, obj):
    return getattr(obj.__class__, "to_json", _default.default)(obj)
_default.default = JSONEncoder().default
JSONEncoder.default = _default
# end lines ***for using method to_json in objects ***


# instantiate the Flask application
app = Flask(__name__)

# random 'secret_key' is used for persisting data in secure cookie
app.secret_key = os.getenv("SECRET_KEY")
# open browser dev tool to see the cookies
app.session_cookie_name = os.getenv("SESSION_COOKIE_NAME")
# instantiate our search engine
search_engine = SearchEngine()
# instantiate our in memory persistence
analytics_data = AnalyticsData()
# instantiate RAG generator
rag_generator = RAGGenerator()

# load documents corpus into memory.
full_path = os.path.realpath(__file__)
path, filename = os.path.split(full_path)
file_path = path + "/" + os.getenv("DATA_FILE_PATH")
corpus = load_corpus(file_path)
# Log first element of corpus to verify it loaded correctly:
print(f"\nCorpus is loaded... \n\tFirst element: {list(corpus.values())[0]}\n\tNumber of elements: {len(corpus)}")

search_engine.build_index(corpus) # if we do this now we don't need to do it for every call
print("\nIndex built... \n")


# analytic hooks, to run before and after each request
# before: 
@app.before_request
def _analytics_before():
    if request.path.startswith('/static/'): return

    '''
    agent = httpagentparser.detect(request.headers.get('User-Agent', ''))
    session['session_id'] = analytics_data.get_or_create_session( search_query, session_id=session.get("session_id"), visitor_id=session.get("visitor_id"))
    g.session_id = session['session_id']

    # Before EVERY request, the same visitor/session is retrieved, not re-created.

    # dwell time: when the user leaves a doc page, record how long they stayed
    navigating_away = True
    if request.path == '/doc_details' and 'last_click' in session:
        if request.args.get('pid') == session['last_click']['pid']:
            navigating_away = False  # refresh of the same doc
    if navigating_away and 'last_click' in session:
        lc = session.pop('last_click')
        analytics_data.record_dwell(lc['click_id'], time.time() - lc['ts'])
    '''
    '''
    FLASK NOTES
        * https://www.geeksforgeeks.org/python/using-request-args-for-a-variable-url-in-flask/
        * https://flask.palletsprojects.com/en/stable/api/#flask.Request.path
    - request.args.get("pid")           ===> Get the value of the 'name' parameter from the URL
    - request.path == "/doc_details"    ===> the path part of the URL after root_path (used for routing within the application) 
    '''

    try:
        agent = httpagentparser.detect(request.headers.get("User-Agent", ""))
        visitor_id = analytics_data.get_or_create_visitor(request.remote_addr, agent)
        session_id, _ = analytics_data.get_or_create_session(session.get("session_id"), visitor_id)

        session["visitor_id"] = visitor_id
        session["session_id"] = session_id

        # the original index() and doc_details() read session['some_var'] (vamos que si no peta)
        session.setdefault("some_var", "Some value that is kept in session")
        analytics_data.set_current_context(session_id, visitor_id)
        g.analytics = {"session_id": session_id, "visitor_id": visitor_id}

        # AI assisted: Stopwarch - disables session["last click"] and records the elapsed time. If athe user is leaving the doc, stop & record elapsed time, if not keep going
        if "last_click" in session:
            navigating_away = True # leaving the doc
            if ( request.path == "/doc_details" and request.args.get("pid") == session["last_click"]["pid"] ):
                navigating_away = False  # its a refresh of the same document, not leaving
            if navigating_away:
                lc = session.pop("last_click")
                analytics_data.record_dwell( lc["click_id"], time.time() - lc["ts"] ) # frm analytics
        # end AI
        # log clicks on /doc_details with search context 
        if request.path == "/doc_details": 
            pid = request.args.get("pid")
            search_id = request.args.get("search_id")
            rank = request.args.get("rank")
            if pid and search_id and rank: # if the 3 args exist in the url
                try:
                    click_id = analytics_data.log_click(pid, search_id, int(rank), session_id, visitor_id)
                    session["last_click"] = {
                        "click_id": click_id,
                        "pid": pid,
                        "ts": time.time(),
                    }
                except (ValueError, KeyError) as e:
                    print(f"[analytics] could not log click: {e}")

    except Exception as e:
        print(f"[analytics] before_request error: {e}")

    
@app.after_request
def _analytics_after(response):
    if not request.path.startswith('/static/') and hasattr(g, 'session_id'):
        analytics_data.log_request( g.analytics["session_id"], g.analytics["visitor_id"], request.path, request.method, response.status_code )
    return response



# Home URL "/"
@app.route('/')
def index():
    print("starting home url /...")

    # flask server creates a session by persisting a cookie in the user's browser.
    # the 'session' object keeps data between multiple requests. Example:

    user_agent = request.headers.get('User-Agent')
    print("Raw user browser:", user_agent)

    user_ip = request.remote_addr
    agent = httpagentparser.detect(user_agent)

    print("Remote IP: {} - JSON user browser {}".format(user_ip, agent))
    print(session)
    return render_template('index.html', page_title="Welcome")


# we have get / post to be able to go to the details page and then come back
# https://www.geeksforgeeks.org/python/python-flask-redirect-and-errors/
@app.route('/search', methods=['GET', 'POST'])
def search_form_post():
    if request.method == "POST": # here we set
        search_query = request.form['search-query']
        search_id = analytics_data.save_query_terms(search_query, session.get("session_id")) # added session id

        results = search_engine.search(search_query, search_id, corpus)

        # generate RAG response based on user query and retrieved results
        rag_response = rag_generator.generate_response(search_query, results)["answer"]
        # print("RAG response:", rag_response)

        session['last_search_query'] = search_query
        session['last_search_id'] = search_id
        session['last_rag_response'] = rag_response
        # print(session)
    else: # here we get
        search_query = session.get('last_search_query')
        search_id = session.get('last_search_id')

        if not search_query: return redirect('/')
        if not search_id: # session lost id (if you leave for 30+' or smth)
            search_id = analytics_data.save_query_terms(search_query)
            session['last_search_id'] = search_id

        results = search_engine.search(search_query, search_id, corpus)
        rag_response = session.get('last_rag_response', " ")

    found_count = len(results)
    session['last_found_count'] = found_count

    return render_template('results.html', results_list=results, page_title="Results", found_counter=found_count, rag_response=rag_response, query=search_query)
    


@app.route('/doc_details', methods=['GET'])
def doc_details():
    """
    Show document details page
    ### Replace with your custom logic ###
    """

    # getting request parameters:
    # user = request.args.get('user')
    print("doc details session: ")
    print(session)


    # get the query string parameters from request
    clicked_doc_id = request.args["pid"]
    print("click in id={}".format(clicked_doc_id))

    """
    # store data in statistics table 1
    if clicked_doc_id in analytics_data.fact_clicks.keys():
        analytics_data.fact_clicks[clicked_doc_id] += 1
    else:
        analytics_data.fact_clicks[clicked_doc_id] = 1
    """
    # adapt to all the shit we added on the analythics department
    # the log_click call handles the fact_clicks. log_click increments fact_clicks internally, so the counter is identical to before, plus it records the click fact for the analytics dashboard.
    query_id = request.args.get("search_id")
    visitor_id = request.args.get("visitor_id")
    session_id = request.args.get("session_id")
    rank = request.args.get("rank")

    click_id = analytics_data.log_click(clicked_doc_id, query_id, int(rank) if rank and rank.isdigit() else 0, session_id, visitor_id)
    session['last_click'] = {
        'click_id': click_id,
        'pid': clicked_doc_id,
        'ts': time.time(),
    }
        
    # print("fact_clicks count for id={} is {}".format(clicked_doc_id, analytics_data.fact_clicks[clicked_doc_id]))
    # print(analytics_data.fact_clicks)
    return render_template('doc_details.html', page_title="Document Details", doc=corpus.get(clicked_doc_id))


@app.route('/stats', methods=['GET'])
def stats():
    """
    Show simple statistics example. ### Replace with yourdashboard ###
    :return:
    """

    docs = []
    for doc_id in analytics_data.fact_clicks:
        row: Document = corpus[doc_id]
        count = analytics_data.fact_clicks[doc_id]
        doc = StatsDocument(pid=row.pid, title=row.title, description=row.description, url=row.url, count=count)
        docs.append(doc)
    
    # simulate sort by ranking
    docs.sort(key=lambda doc: doc.count, reverse=True)
    return render_template('stats.html', clicks_data=docs)


@app.route('/dashboard', methods=['GET'])
def dashboard():
    visited_docs = []
    for doc_id in analytics_data.fact_clicks.keys():
        d: Document = corpus[doc_id]
        doc = ClickedDoc(doc_id, d.description, analytics_data.fact_clicks[doc_id])
        visited_docs.append(doc)

    # simulate sort by ranking
    visited_docs.sort(key=lambda doc: doc.counter, reverse=True)

    for doc in visited_docs: print(doc)
    return render_template('dashboard.html', page_title="Dashboard", visited_docs=visited_docs, summary=analytics_data.get_summary(), charts=analytics_data.get_charts(corpus), tables=analytics_data.get_tables(corpus) )


# New route added for generating an examples of basic Altair plot (used for dashboard)
# @app.route('/plot_number_of_views', methods=['GET'])
# def plot_number_of_views():
#     return analytics_data.plot_number_of_views()


if __name__ == "__main__":
    app.run(port=8088, host="0.0.0.0", threaded=False, debug=os.getenv("DEBUG"))
