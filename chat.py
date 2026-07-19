"""
chat.py — the RAG + live-fallback layer.

Flow:
1. Try answering from stored articles (fast, no extra API calls).
2. Gemini self-assesses: is that actually enough to answer well?
3. If not, fetch fresh results from NewsAPI live, answer from those instead.
4. Save the newly fetched articles to the database too - so the next
   scheduled summarizer run picks them up and properly classifies them
   for the regular feed. The chat feature ends up feeding the pipeline.

This is the full agent loop (perceive -> reason -> act -> remember),
just triggered by your question instead of a timer.
"""

import json
from google.genai import errors, types
import db
import news_fetcher
import embeddings
import summarizer  # reuses call_gemini_with_retry, the model config, and the client

TOP_K_ARTICLES = 8  # how many most-relevant articles to hand Gemini, regardless of archive size


def build_context(question: str, region=None) -> str | None:
    """
    Semantic search: embeds the question, compares it against every
    stored article's embedding, and returns only the TOP_K most relevant
    ones - not everything, so this stays fast and cheap even as the
    archive grows into the thousands.
    """
    articles = db.get_embedded_articles(region=region, limit=500)
    if not articles:
        return None

    question_vector = embeddings.embed_text(question, task_type="RETRIEVAL_QUERY")

    scored = []
    for a in articles:
        try:
            article_vector = embeddings.embedding_from_json(a["embedding"])
        except (TypeError, json.JSONDecodeError):
            continue
        similarity = embeddings.cosine_similarity(question_vector, article_vector)
        scored.append((similarity, a))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    top_articles = [a for _, a in scored[:TOP_K_ARTICLES]]

    if not top_articles:
        return None

    lines = [
        f"- [{a['category']}] {a['title']} ({a['source']}, {a['published_at'][:10]}): {a['summary']}"
        for a in top_articles
    ]
    return "\n".join(lines)


def clean_json(text: str) -> dict:
    """Strips markdown fences and parses JSON, with a safe fallback."""
    text = text.strip().replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


def fetch_live_and_remember(search_query: str, region_hint=None):
    """
    Hits NewsAPI directly for fresh results (bypassing the scheduled
    pipeline), and saves whatever it finds into the database so the
    next summarizer run classifies them properly for the main feed too.
    Returns the raw articles for immediate use in answering right now.
    """
    try:
        live_articles = news_fetcher.fetch_topic(search_query, page_size=5)
    except Exception as e:
        print(f"[chat] Live fetch failed: {e}")
        return []

    for a in live_articles:
        try:
            region_guess = "pakistan" if news_fetcher.is_actually_relevant(a, "pakistan") else "worldwide"
            db.save_article(
                url=a["url"],
                title=a["title"],
                source=a.get("source", {}).get("name", "unknown"),
                topic=f"chat-query: {search_query}",
                region=region_guess,
                published_at=a.get("publishedAt", ""),
                raw_snippet=a.get("description") or "",
            )
        except Exception:
            pass  # best-effort persistence - don't let a save failure break the chat answer

    return live_articles


def ask_with_web_grounding(question: str) -> str:
    """
    Last-resort tier: uses Gemini's built-in Google Search grounding to
    answer from the live web directly - broader than NewsAPI's limited
    source list. Free up to 5,000 grounded prompts/month, so keep this
    as a rare fallback, not the default path, to stay comfortably inside that.
    """
    grounding_tool = types.Tool(google_search=types.GoogleSearch())
    config = types.GenerateContentConfig(tools=[grounding_tool])

    prompt = f"""Answer this question using current web information: {question}
Answer in 2-4 sentences, plain easy language."""

    response = summarizer.client.models.generate_content(
        model=summarizer.MODEL, contents=prompt, config=config
    )
    return response.text.strip()


def ask(question: str, region=None) -> str:
    """
    Answers a question, live-fetching if stored articles aren't enough.
    """
    context = build_context(question, region=region)

    assessment_prompt = f"""You are a news assistant. Below are recent articles you have stored.

ARTICLES:
{context or "(nothing stored yet)"}

QUESTION: {question}

Decide if these articles contain enough information to answer well.
Respond with ONLY a JSON object, no markdown fences:
{{
  "answer": "your best answer using ONLY the articles above - empty string if not enough",
  "sufficient": true or false,
  "search_query": "a short 2-5 word web search query that would find fresh info for this question"
}}
"""

    try:
        response = summarizer.call_gemini_with_retry(assessment_prompt)
        result = clean_json(response.text)
    except errors.APIError as e:
        return f"Something went wrong reaching the AI service: {e}"

    if result.get("sufficient") and result.get("answer"):
        return result["answer"]

    # Stored data wasn't enough - the agent decides to go get fresh data.
    search_query = result.get("search_query") or question
    print(f"[chat] Stored articles insufficient - fetching live for: {search_query}")

    live_articles = fetch_live_and_remember(search_query)

    if not live_articles:
        # NewsAPI also came up empty - reach for the broader web as the last resort.
        print(f"[chat] NewsAPI had nothing either - falling back to web grounding for: {question}")
        try:
            return ask_with_web_grounding(question)
        except errors.APIError as e:
            return (result.get("answer") or "").strip() or (
                f"I couldn't find anything on that, even checking the live web: {e}"
            )

    live_lines = [
        f"- {a['title']} ({a.get('source', {}).get('name', 'unknown')}): {a.get('description') or ''}"
        for a in live_articles
    ]
    live_context = "\n".join(live_lines)

    final_prompt = f"""You are a news assistant. Your stored articles didn't have enough info,
so here are fresh live search results instead. Answer the question using these.

LIVE SEARCH RESULTS:
{live_context}

QUESTION: {question}

Answer in 2-4 sentences, plain easy language, mention the source if useful.
"""

    try:
        final_response = summarizer.call_gemini_with_retry(final_prompt)
        return final_response.text.strip()
    except errors.APIError as e:
        return f"Found live results but couldn't summarize them: {e}"