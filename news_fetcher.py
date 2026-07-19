import os
import requests
from dotenv import load_dotenv
import db

load_dotenv()

NEWS_API_KEY = os.environ.get("NEWS_API_KEY")
BASE_URL = "https://newsapi.org/v2/everything"

TOPICS = ["technology", "world news"]


def fetch_topic(topic: str, page_size: int = 10):
    if not NEWS_API_KEY:
        raise RuntimeError("NEWS_API_KEY not found — check your .env file")

    params = {
        "q": topic,
        "language": "en",
        "sortBy": "publishedAt",
        "pageSize": page_size,
        "apiKey": NEWS_API_KEY,
    }
    response = requests.get(BASE_URL, params=params, timeout=10)
    response.raise_for_status()
    return response.json().get("articles", [])


def fetch_all_topics():
    db.init_db()
    new_count = 0

    for topic in TOPICS:
        print(f"Fetching topic: {topic}...")
        articles = fetch_topic(topic)
        for article in articles:
            was_new = db.save_article(
                url=article["url"],
                title=article["title"],
                source=article["source"]["name"],
                topic=topic,
                published_at=article["publishedAt"],
                raw_snippet=article.get("description") or "",
            )
            if was_new:
                new_count += 1

    return new_count


if __name__ == "__main__":
    added = fetch_all_topics()
    print(f"Done. Added {added} new articles to the database.")