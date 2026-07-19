"""
summarizer.py — the LLM reasoning step.

Takes raw articles sitting in the database (title + short snippet from NewsAPI)
and asks Gemini to: (1) write a 2-3 sentence summary, (2) assign a category tag.
This is the first real "agent" decision: the LLM is producing structured
judgments (category) from unstructured input (article text) - not just
passing text through.
"""

import os
import json
import time
from dotenv import load_dotenv
from google import genai
from google.genai import errors
import db

load_dotenv()

client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
MODEL = "gemini-2.5-flash-lite"

CATEGORIES = ["technology", "world", "business", "science", "politics", "other"]

# Free tier allows 5 requests/minute for this model = 1 every 12s minimum.
# 13s gives a small safety buffer so we don't shave it too close.
SECONDS_BETWEEN_REQUESTS = 5


def call_gemini_with_retry(prompt: str, max_retries: int = 4):
    """
    Calls Gemini, and if it hits a rate limit (429) or temporary
    server overload (503), waits and tries again instead of crashing
    the whole batch. Standard practice for any production LLM call.
    """
    for attempt in range(max_retries):
        try:
            return client.models.generate_content(model=MODEL, contents=prompt)
        except errors.ClientError as e:
            if "RESOURCE_EXHAUSTED" in str(e) and attempt < max_retries - 1:
                wait = 20 * (attempt + 1)  # wait longer each retry: 20s, 40s, 60s...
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
    """
    Sends one article to Gemini, asks for a JSON response with a summary + category.
    Returns a dict: {"summary": "...", "category": "..."}
    """
    prompt = f"""You are summarizing a news article for a personal news digest in easy words.

Title: {title}
Snippet: {snippet}

Respond with ONLY a JSON object, no other text, no markdown code fences:
{{"summary": "a neutral 2-3 sentence summary", "category": "one of {CATEGORIES}"}}
"""

    response = call_gemini_with_retry(prompt)

    # Gemini sometimes wraps JSON in ```json fences despite instructions - strip them defensively
    text = response.text.strip()
    text = text.replace("```json", "").replace("```", "").strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # Fallback: if the model didn't return clean JSON, don't crash the whole batch
        parsed = {"summary": snippet or title, "category": "other"}

    return parsed


def process_unsummarized():
    """
    Finds every article waiting for a summary, processes each through Gemini,
    and saves the result. Returns how many were processed.
    """
    pending = db.get_unsummarized_articles()
    print(f"Found {len(pending)} articles to summarize...")

    processed = 0
    for i, article in enumerate(pending):
        result = summarize_article(article["title"], article["raw_snippet"])
        db.update_summary(article["id"], result["summary"], result["category"])
        print(f"  {article['title'][:60]}... -> [{result['category']}]")
        processed += 1

        # Pause between requests to stay under the free-tier rate limit -
        # skip the wait after the very last article, no need to delay then.
        if i < len(pending) - 1:
            time.sleep(SECONDS_BETWEEN_REQUESTS)

    return processed


if __name__ == "__main__":
    count = process_unsummarized()
    print(f"Done. Summarized {count} articles.")