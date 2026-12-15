# Dispatch — News Agent

Dispatch is a personal news dashboard for Pakistan and worldwide coverage. It collects English-language headlines from NewsAPI, uses Gemini to summarize each story from its title and description, and lets you ask questions about the news.

## Run locally

Use Python 3.10 or newer. You will need API keys from [NewsAPI](https://newsapi.org/) and [Google AI Studio](https://aistudio.google.com/apikey).

```sh
git clone https://github.com/ARHAMJAMSHAID2003/news-agent.git
cd news-agent
python -m venv .venv
```

Activate the environment with `.\.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` on macOS and Linux. Then install the dependencies.

```sh
python -m pip install -r requirements.txt
```

Create a file named `.env` alongside `main.py` and replace both placeholders with your keys.

```dotenv
NEWS_API_KEY=your_newsapi_key
GEMINI_API_KEY=your_gemini_key
```

Start the server from the repository folder.

```sh
python -m uvicorn main:app
```

Open [the dashboard](http://127.0.0.1:8000). The first refresh starts in the background, so the feed may be empty at first. Watch the terminal for fetch and summarization progress, then reload the dashboard.

## How the feed and chat work

- **Feed.** While the server runs, it checks for stories every three hours. Gemini categorizes each story and assigns it to the Pakistan or worldwide feed. The app filters out repeated URLs and uses embeddings to detect similar coverage within each region.
- **Archive.** The app creates `news.db` in the project folder. SQLite stores article links, summaries, categories, and embeddings across restarts.
- **Chat.** Try asking “What are the latest economic stories in Pakistan?” The app retrieves up to eight relevant archived stories. If those stories offer too little information, it queries NewsAPI. If that search returns no stories, it tries Gemini with Google Search.

## API

Explore the endpoints in the local [interactive API docs](http://127.0.0.1:8000/docs).

| Request | What it does |
| --- | --- |
| `GET /api/feed` | Returns up to 30 summarized articles. Add `?region=pakistan` or `?region=worldwide` to filter the feed. |
| `GET /api/refresh` | Starts a background refresh and returns immediately. |
| `POST /api/chat` | Accepts JSON such as `{"question":"What are the latest business stories?","region":"worldwide"}` and returns an `answer`. The region is optional. |

To change the tracked searches, edit `TOPIC_SETS` in [news_fetcher.py](news_fetcher.py). To change the refresh interval, edit `HOURS_BETWEEN_REFRESHES` in [main.py](main.py).
