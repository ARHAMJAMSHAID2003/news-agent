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
            published_at TEXT,
            raw_snippet TEXT,
            full_text TEXT,
            summary TEXT,
            category TEXT,
            fetched_at TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def save_article(url, title, source, topic, published_at, raw_snippet):
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO articles (url, title, source, topic, published_at, raw_snippet, fetched_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (url, title, source, topic, published_at, raw_snippet, datetime.now().isoformat()),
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


def update_summary(article_id, summary, category):
    conn = get_connection()
    conn.execute(
        "UPDATE articles SET summary = ?, category = ? WHERE id = ?",
        (summary, category, article_id),
    )
    conn.commit()
    conn.close()


def get_feed(limit=30):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM articles WHERE summary IS NOT NULL ORDER BY fetched_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


if __name__ == "__main__":
    init_db()
    print(f"Database ready at {DB_PATH}")