"""
summarizer.py — the LLM reasoning step.

Takes raw articles sitting in the database and asks Gemini to:
1. Write a 2-3 sentence summary
2. Assign a category tag
3. Judge whether the article is genuinely Pakistan-relevant - using real
   contextual understanding (e.g. recognizing "Karachi" implies Pakistan)
   rather than the crude keyword-matching we started with.

This is the agent's central reasoning step: turning unstructured text
into structured judgments the rest of the system can act on.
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
MODEL = "gemini-3.1-flash-lite"

CATEGORIES = ["technology", "world", "business", "science", "politics", "other"]

# gemini-3.1-flash-lite free tier allows 30 requests/minute - 3s gives a safety buffer.
SECONDS_BETWEEN_REQUESTS = 3


def call_gemini_with_retry(prompt: str, max_retries: int = 4):
    """
    Calls Gemini, and if it hits a rate limit (429) or temporary
    server overload (503), waits and tries again instead of crashing
    the whole batch.
    """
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
    """
    Sends one article to Gemini, asks for a JSON response with a summary,
    category, and a genuine relevance judgment for Pakistan - not just
    keyword presence, but real understanding (e.g. Karachi/Lahore/Islamabad
    references, Pakistani institutions, etc. should count even without
    the literal word "Pakistan" appearing).
    """
    prompt = f"""You are reading a news article for a personal news digest, in easy words.

Title: {title}
Snippet: {snippet}

Respond with ONLY a JSON object, no other text, no markdown code fences:
{{
  "summary": "a neutral 2-3 sentence summary in easy words",
  "category": "one of {CATEGORIES}",
  "is_pakistan_relevant": true or false - true only if this article is genuinely
    about Pakistan, its cities, government, economy, or people as the main subject -
    not just a passing mention (e.g. a cricket match played abroad against Pakistan's
    team is NOT primarily Pakistan-relevant; a policy change in Islamabad IS)
}}
"""

    response = call_gemini_with_retry(prompt)

    text = response.text.strip()
    text = text.replace("```json", "").replace("```", "").strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = {"summary": snippet or title, "category": "other", "is_pakistan_relevant": False}

    return parsed


def process_unsummarized():
    """
    Finds every article waiting for a summary, processes each through Gemini,
    and saves the result - including correcting the region tag based on
    Gemini's actual relevance judgment, not just the original search query
    that happened to fetch it.
    """
    pending = db.get_unsummarized_articles()
    print(f"Found {len(pending)} articles to summarize...")

    processed = 0
    for i, article in enumerate(pending):
        result = summarize_article(article["title"], article["raw_snippet"])

        final_region = "pakistan" if result.get("is_pakistan_relevant") else "worldwide"

        db.update_summary(
            article["id"], result["summary"], result["category"], region=final_region
        )
        print(f"  {article['title'][:60]}... -> [{result['category']}] region={final_region}")
        processed += 1

        if i < len(pending) - 1:
            time.sleep(SECONDS_BETWEEN_REQUESTS)

    return processed


if __name__ == "__main__":
    count = process_unsummarized()
    print(f"Done. Summarized {count} articles.")
