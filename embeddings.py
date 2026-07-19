"""
embeddings.py — turns text into meaning-vectors.

Used for two things:
1. Semantic search in chat.py - find articles related to a question's
   MEANING, not just shared keywords.
2. Duplicate detection in summarizer.py - two articles covering the same
   underlying story end up as nearby vectors, even with totally different
   wording, so we can catch near-duplicates a keyword check would miss.
"""

import os
import json
import numpy as np
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768  # smaller than the max (3072) - plenty for our small archive, cheaper to store


def embed_text(text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list:
    """
    Converts text into a vector (list of numbers).
    task_type matters: embedding a STORED article uses "RETRIEVAL_DOCUMENT",
    embedding a user's QUESTION uses "RETRIEVAL_QUERY" - Gemini optimizes
    each differently under the hood for better search matching between them.
    """
    result = client.models.embed_content(
        model=EMBED_MODEL,
        contents=text,
        config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBED_DIM),
    )
    return result.embeddings[0].values


def cosine_similarity(a: list, b: list) -> float:
    """
    Measures how similar two vectors' directions are, from -1 (opposite)
    to 1 (identical meaning). This is the standard way to compare embeddings.
    """
    a, b = np.array(a), np.array(b)
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) + 1e-9
    return float(np.dot(a, b) / denom)


def embedding_to_json(vector: list) -> str:
    return json.dumps(vector)


def embedding_from_json(text: str) -> list:
    return json.loads(text)