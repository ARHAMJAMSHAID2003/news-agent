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
            embedding TEXT,
            fetched_at TEXT NOT NULL
        )
    """)
    conn.commit()

    # Migrations for columns added after the table first existed -
    # safe to re-run, each just does nothing if the column is already there.
    for col_def in ["region TEXT DEFAULT 'worldwide'", "embedding TEXT"]:
        try:
            conn.execute(f"ALTER TABLE articles ADD COLUMN {col_def}")
            conn.commit()
        except sqlite3.OperationalError:
            pass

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


def update_summary(article_id, summary, category, region=None, embedding_json=None):
    """
    Saves the LLM's summary + category, optionally corrects the region,
    and optionally stores the article's embedding vector (as JSON text).
    """
    conn = get_connection()
    fields = ["summary = ?", "category = ?"]
    values = [summary, category]

    if region:
        fields.append("region = ?")
        values.append(region)
    if embedding_json:
        fields.append("embedding = ?")
        values.append(embedding_json)

    values.append(article_id)
    conn.execute(f"UPDATE articles SET {', '.join(fields)} WHERE id = ?", values)
    conn.commit()
    conn.close()


def delete_article(article_id):
    """Removes an article entirely - used when we detect it's a duplicate."""
    conn = get_connection()
    conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
    conn.commit()
    conn.close()


def get_embedded_articles(region=None, limit=500):
    """
    Returns summarized articles that HAVE an embedding stored - used for
    semantic search and duplicate detection. Capped at a reasonable limit
    so this stays fast even as the archive grows.
    """
    conn = get_connection()
    if region:
        rows = conn.execute(
            "SELECT * FROM articles WHERE embedding IS NOT NULL AND region = ? ORDER BY fetched_at DESC LIMIT ?",
            (region, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM articles WHERE embedding IS NOT NULL ORDER BY fetched_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_feed(limit=30, region=None):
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