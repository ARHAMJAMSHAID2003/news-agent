"""
main.py — the web server AND the automated trigger.

This now does two jobs:
1. Serves the website (same as before)
2. Runs a background scheduler that automatically fetches + summarizes
   fresh news every few hours, with no manual command-running needed.
"""

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime
from pydantic import BaseModel
import threading
import db
import news_fetcher
import summarizer
import chat

HOURS_BETWEEN_REFRESHES = 3


def run_pipeline():
    """
    This is the whole agent loop in one function: fetch fresh articles,
    then summarize whatever's new. Called automatically by the scheduler,
    and also once when the server first starts.
    """
    print("\n[scheduler] Running news pipeline...")
    try:
        added = news_fetcher.fetch_all_topics()
        print(f"[scheduler] Fetched {added} new articles.")
        summarized = summarizer.process_unsummarized()
        print(f"[scheduler] Summarized {summarized} articles.")
    except Exception as e:
        # A failed run should never crash the whole server - log it and move on.
        # The next scheduled run will simply try again.
        print(f"[scheduler] Pipeline run failed: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # This block runs once, when the server starts up.
    db.init_db()

    scheduler = BackgroundScheduler()
    # next_run_time=now makes it fire immediately on startup, THEN every N hours after -
    # without this, "interval" jobs wait a full interval before their first run.
    scheduler.add_job(
        run_pipeline, "interval", hours=HOURS_BETWEEN_REFRESHES,
        next_run_time=datetime.now(),
    )
    scheduler.start()
    print(f"[scheduler] Started - will refresh news every {HOURS_BETWEEN_REFRESHES} hours.")

    yield  # the server runs here, handling requests, until shutdown

    scheduler.shutdown()


app = FastAPI(lifespan=lifespan)


@app.get("/api/feed")
def api_feed(region: str = None):
    """
    Returns articles as JSON. Pass ?region=pakistan or ?region=worldwide
    to filter; omit it to get everything.
    """
    articles = db.get_feed(limit=30, region=region)
    return {"articles": articles}


@app.get("/api/refresh")
def api_refresh():
    """
    Manual override - visit this URL anytime to kick off an immediate
    fetch+summarize. Runs in a background thread so the page responds
    instantly instead of the browser hanging for several minutes while
    ~30 articles get rate-limit-delayed through Gemini one at a time.
    Check the /api/feed or the site itself a few minutes later to see results.
    """
    threading.Thread(target=run_pipeline, daemon=True).start()
    return {"status": "refresh started in background - check back in a few minutes"}


class ChatRequest(BaseModel):
    question: str
    region: str = None


@app.post("/api/chat")
def api_chat(req: ChatRequest):
    """
    Answers a question using the RAG layer in chat.py - grounded in
    whatever articles are actually in the database right now.
    """
    answer = chat.ask(req.question, region=req.region)
    return {"answer": answer}


@app.get("/")
def serve_homepage():
    return FileResponse("static/index.html")


app.mount("/static", StaticFiles(directory="static"), name="static")