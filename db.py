"""
db.py — persistent memory for the news agent.
"""

import sqlite3
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).parent / "news.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL,
            source TEXT,
            topic TEXT,
            region TEXT DEFAULT 'worldwide',
            published_at TEXT,
            raw_snippet TEXT,
            full_text TEXT,
            summary TEXT,
            category TEXT,
            fetched_at TEXT NOT NULL
        )
    """)
    conn.commit()

    # Migration: if you're upgrading an existing database that was created
    # before the "region" column existed, add it without losing old data.
    try:
        conn.execute("ALTER TABLE articles ADD COLUMN region TEXT DEFAULT 'worldwide'")
        conn.commit()
    except sqlite3.OperationalError:
        pass  # column already exists - totally fine, nothing to do

    conn.close()


def save_article(url, title, source, topic, published_at, raw_snippet, region="worldwide"):
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO articles (url, title, source, topic, region, published_at, raw_snippet, fetched_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (url, title, source, topic, region, published_at, raw_snippet, datetime.now().isoformat()),
        )
        conn.commit()
        was_new = True
    except sqlite3.IntegrityError:
        was_new = False
    conn.close()
    return was_new


def get_unsummarized_articles():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM articles WHERE summary IS NULL").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_summary(article_id, summary, category, region=None):
    """
    Called after the LLM processes an article - saves its summary + category.
    If region is given, also overwrites the region tag with the LLM's actual
    judgment (more accurate than the keyword search that originally fetched it).
    """
    conn = get_connection()
    if region:
        conn.execute(
            "UPDATE articles SET summary = ?, category = ?, region = ? WHERE id = ?",
            (summary, category, region, article_id),
        )
    else:
        conn.execute(
            "UPDATE articles SET summary = ?, category = ? WHERE id = ?",
            (summary, category, article_id),
        )
    conn.commit()
    conn.close()


def get_feed(limit=30, region=None):
    """
    Latest summarized articles, newest first.
    If region is given ("pakistan" or "worldwide"), only returns that region's articles.
    If region is None, returns everything.
    """
    conn = get_connection()
    if region:
        rows = conn.execute(
            "SELECT * FROM articles WHERE summary IS NOT NULL AND region = ? ORDER BY fetched_at DESC LIMIT ?",
            (region, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM articles WHERE summary IS NOT NULL ORDER BY fetched_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


if __name__ == "__main__":
    init_db()
    print(f"Database ready at {DB_PATH}")
