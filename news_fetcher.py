"""
news_fetcher.py — talks to NewsAPI.org, hands new articles to db.py.

Now fetches two separate "regions": Pakistan-focused news (local + world
affairs relevant to Pakistan) and worldwide news (tech/business focused,
e.g. for a US-style audience). Each article is tagged with its region so
the frontend can filter between them without re-fetching.
"""

import os
import requests
from dotenv import load_dotenv
import db

load_dotenv()

NEWS_API_KEY = os.environ.get("NEWS_API_KEY")
BASE_URL = "https://newsapi.org/v2/everything"

# Edit these lists any time to change what gets tracked per region.
TOPIC_SETS = {
    "pakistan": [
        "Pakistan",
        "Pakistan politics economy",
        "Pakistan world affairs",
        "Pakistan crimes",
    ],
    "worldwide": [
        "technology",
        "artificial intelligence",
        "world business",
    ],
}


def fetch_topic(topic: str, page_size: int = 10):
    """Calls NewsAPI's /everything endpoint for a single topic/query."""
    if not NEWS_API_KEY:
        raise RuntimeError(
            "NEWS_API_KEY not found. Did you copy .env.example to .env "
            "and paste your real key in?"
        )

    params = {
        "q": topic,
        "language": "en",
        "sortBy": "publishedAt",
        "pageSize": page_size,
        "apiKey": NEWS_API_KEY,
    }

    response = requests.get(BASE_URL, params=params, timeout=10)
    response.raise_for_status()
    data = response.json()

    return data.get("articles", [])


def fetch_all_topics():
    """
    Loops through every region and its topics, saves new articles
    tagged with which region they belong to.
    Returns how many NEW articles were added across both regions.
    """
    db.init_db()
    new_count = 0

    for region, topics in TOPIC_SETS.items():
        for topic in topics:
            print(f"Fetching [{region}] topic: {topic}...")
            articles = fetch_topic(topic)

            for article in articles:
                was_new = db.save_article(
                    url=article["url"],
                    title=article["title"],
                    source=article["source"]["name"],
                    topic=topic,
                    region=region,
                    published_at=article["publishedAt"],
                    raw_snippet=article.get("description") or "",
                )
                if was_new:
                    new_count += 1

    return new_count


if __name__ == "__main__":
    added = fetch_all_topics()
    print(f"Done. Added {added} new articles to the database.")
