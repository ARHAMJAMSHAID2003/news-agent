"""
summarizer.py — the LLM reasoning step.

For each new article: summarize, categorize, judge Pakistan-relevance,
generate an embedding, and check that embedding against recently stored
articles to catch near-duplicate stories (same event, different wording)
before they clutter the feed.
"""

import os
import json
import time
from dotenv import load_dotenv
from google import genai
from google.genai import errors
import db
import embeddings

load_dotenv()

client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
MODEL = "gemini-3.1-flash-lite"

CATEGORIES = ["technology", "world", "business", "science", "politics", "other"]
SECONDS_BETWEEN_REQUESTS = 3

# How similar two articles' embeddings need to be to count as "the same story".
# 1.0 = identical meaning, 0.0 = unrelated. 0.90 is strict enough to avoid
# merging genuinely different stories on the same broad topic.
DUPLICATE_THRESHOLD = 0.90


def call_gemini_with_retry(prompt: str, max_retries: int = 4):
    for attempt in range(max_retries):
        try:
            return client.models.generate_content(model=MODEL, contents=prompt)
        except errors.ClientError as e:
            if "RESOURCE_EXHAUSTED" in str(e) and attempt < max_retries - 1:
                wait = 20 * (attempt + 1)
                print(f"    Rate limited - waiting {wait}s before retry...")
                time.sleep(wait)
            else:
                raise
        except errors.ServerError:
            if attempt < max_retries - 1:
                print(f"    Gemini temporarily overloaded - waiting 15s before retry...")
                time.sleep(15)
            else:
                raise
    raise RuntimeError("Gemini call failed after all retries")


def summarize_article(title: str, snippet: str) -> dict:
    prompt = f"""You are reading a news article for a personal news digest, in easy words.

Title: {title}
Snippet: {snippet}

Respond with ONLY a JSON object, no other text, no markdown code fences:
{{
  "summary": "a neutral 2-3 sentence summary in easy words",
  "category": "one of {CATEGORIES}",
  "is_pakistan_relevant": true or false - true only if this article is genuinely
    about Pakistan, its cities, government, economy, or people as the main subject
}}
"""
    response = call_gemini_with_retry(prompt)
    text = response.text.strip().replace("```json", "").replace("```", "").strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = {"summary": snippet or title, "category": "other", "is_pakistan_relevant": False}

    return parsed


def find_duplicate(new_embedding: list, region: str) -> dict:
    """
    Checks the new article's embedding against recently stored ones in
    the same region. Returns the matching article dict if a near-duplicate
    is found, otherwise None.
    """
    existing = db.get_embedded_articles(region=region, limit=200)

    for article in existing:
        try:
            existing_vector = embeddings.embedding_from_json(article["embedding"])
        except (TypeError, json.JSONDecodeError):
            continue

        similarity = embeddings.cosine_similarity(new_embedding, existing_vector)
        if similarity >= DUPLICATE_THRESHOLD:
            return article

    return None


def process_unsummarized():
    """
    Full per-article pipeline: summarize -> embed -> check for duplicates
    -> either delete (if duplicate) or save (if genuinely new).
    """
    pending = db.get_unsummarized_articles()
    print(f"Found {len(pending)} articles to summarize...")

    processed = 0
    duplicates_removed = 0

    for i, article in enumerate(pending):
        result = summarize_article(article["title"], article["raw_snippet"])
        final_region = "pakistan" if result.get("is_pakistan_relevant") else "worldwide"

        embed_text_input = f"{article['title']}. {result['summary']}"
        vector = embeddings.embed_text(embed_text_input, task_type="RETRIEVAL_DOCUMENT")

        duplicate = find_duplicate(vector, final_region)
        if duplicate:
            print(f"  Duplicate of \"{duplicate['title'][:50]}\" - removing: {article['title'][:50]}")
            db.delete_article(article["id"])
            duplicates_removed += 1
        else:
            db.update_summary(
                article["id"], result["summary"], result["category"],
                region=final_region, embedding_json=embeddings.embedding_to_json(vector),
            )
            print(f"  {article['title'][:60]}... -> [{result['category']}] region={final_region}")

        processed += 1
        if i < len(pending) - 1:
            time.sleep(SECONDS_BETWEEN_REQUESTS)

    print(f"Removed {duplicates_removed} duplicate(s).")
    return processed


if __name__ == "__main__":
    count = process_unsummarized()
    print(f"Done. Summarized {count} articles.")