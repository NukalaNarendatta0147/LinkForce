# Web Link Intelligence Dashboard

A modern web version of the Web Structure Mining idea. It crawls seed URLs, builds a directed link graph, ranks pages with PageRank and HITS, highlights weak/orphan-style pages, visualizes the graph, and exports JSON or CSV reports.

## Run

```bash
python server.py
```

Open:

```text
http://127.0.0.1:8000
```

## Features

- Multiple seed URLs
- Same-domain crawling
- Keyword filters
- Crawl limits by page count and depth
- PageRank ranking
- HITS hub and authority scores
- Interactive SVG graph
- Top pages table
- Weak or isolated page list
- JSON and CSV export

## Why This Builds On The Base Project

The original Java project crawls links, stores a graph, applies PageRank/HITS, and visualizes results. This version keeps the same core concept but moves it into a browser dashboard with a simpler run path and report exports.
