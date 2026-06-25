from __future__ import annotations

import csv
import io
import json
import math
import re
import socket
import threading
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
REPORTS: dict[str, dict] = {}


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.title_parts: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            for name, value in attrs:
                if name.lower() == "href" and value:
                    self.links.append(value)
        elif tag.lower() == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data.strip())


@dataclass
class CrawlSettings:
    seeds: list[str]
    max_pages: int = 40
    max_depth: int = 2
    same_domain: bool = True
    keywords: list[str] | None = None


def normalize_url(url: str, base: str | None = None) -> str | None:
    url = url.strip()
    if not url:
        return None
    if base:
        url = urljoin(base, url)
    url, _fragment = urldefrag(url)
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    path = parsed.path or "/"
    if re.search(r"\.(pdf|png|jpg|jpeg|gif|webp|svg|zip|docx?|xlsx?|pptx?)$", path, re.I):
        return None
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    normalized = parsed._replace(netloc=netloc, path=path, params="", query="").geturl()
    return normalized.rstrip("/") if path != "/" else normalized


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def allowed_by_keywords(url: str, keywords: Iterable[str] | None) -> bool:
    keywords = [word.lower().strip() for word in (keywords or []) if word.strip()]
    return not keywords or any(word in url.lower() for word in keywords)


def fetch_links(url: str) -> tuple[list[str], str]:
    req = Request(
        url,
        headers={
            "User-Agent": "WebLinkIntelligenceDashboard/1.0 (+educational crawler)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urlopen(req, timeout=4) as response:
        content_type = response.headers.get("content-type", "")
        if "text/html" not in content_type:
            return [], ""
        raw = response.read(1_000_000)
    html = raw.decode("utf-8", errors="ignore")
    parser = LinkParser()
    parser.feed(html)
    links = [candidate for href in parser.links if (candidate := normalize_url(href, url))]
    title = " ".join(part for part in parser.title_parts if part).strip()
    return links, title


def crawl(settings: CrawlSettings) -> dict:
    seed_urls = [url for seed in settings.seeds if (url := normalize_url(seed))]
    seed_domains = {domain_of(url) for url in seed_urls}
    seed_url_set = set(seed_urls)
    queue: deque[tuple[str, int]] = deque((url, 0) for url in seed_urls)
    visited: set[str] = set()
    graph: dict[str, Counter[str]] = defaultdict(Counter)
    titles: dict[str, str] = {}
    errors: list[dict[str, str]] = []

    started = time.time()
    while queue and len(visited) < settings.max_pages:
        url, depth = queue.popleft()
        if url in visited:
            continue
        if settings.same_domain and domain_of(url) not in seed_domains:
            continue
        if url not in seed_url_set and not allowed_by_keywords(url, settings.keywords):
            continue
        visited.add(url)

        try:
            links, title = fetch_links(url)
            titles[url] = title
        except (HTTPError, URLError, TimeoutError, socket.timeout, ValueError) as exc:
            errors.append({"url": url, "error": str(exc)})
            graph.setdefault(url, Counter())
            continue

        for link in links:
            if settings.same_domain and domain_of(link) not in seed_domains:
                continue
            if not allowed_by_keywords(link, settings.keywords):
                continue
            graph[url][link] += 1
            graph.setdefault(link, Counter())
            if depth + 1 <= settings.max_depth and link not in visited and len(visited) + len(queue) < settings.max_pages * 3:
                queue.append((link, depth + 1))

    nodes = sorted(set(graph.keys()) | visited)
    if seed_urls and not nodes:
        errors.append(
            {
                "url": ", ".join(seed_urls),
                "error": "No pages were crawled. Check the seed URL, network access, or use fewer keyword filters.",
            }
        )
    edges = [
        {"source": source, "target": target, "weight": weight}
        for source, targets in graph.items()
        for target, weight in targets.items()
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "titles": titles,
        "errors": errors,
        "stats": {
            "seed_count": len(seed_urls),
            "visited_pages": len(visited),
            "node_count": len(nodes),
            "edge_count": len(edges),
            "elapsed_seconds": round(time.time() - started, 2),
        },
    }


def page_rank(nodes: list[str], edges: list[dict], iterations: int = 50, damping: float = 0.85) -> dict[str, float]:
    if not nodes:
        return {}
    outgoing: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        outgoing[edge["source"]].extend([edge["target"]] * max(1, int(edge["weight"])))
    ranks = {node: 1.0 / len(nodes) for node in nodes}
    base = (1.0 - damping) / len(nodes)
    for _ in range(iterations):
        next_ranks = {node: base for node in nodes}
        sink_rank = sum(ranks[node] for node in nodes if not outgoing[node])
        sink_share = damping * sink_rank / len(nodes)
        for node in nodes:
            next_ranks[node] += sink_share
        for source, targets in list(outgoing.items()):
            if not targets:
                continue
            share = damping * ranks[source] / len(targets)
            for target in targets:
                next_ranks[target] += share
        ranks = next_ranks
    return ranks


def hits(nodes: list[str], edges: list[dict], iterations: int = 50) -> tuple[dict[str, float], dict[str, float]]:
    hubs = {node: 1.0 for node in nodes}
    authorities = {node: 1.0 for node in nodes}
    incoming: dict[str, list[str]] = defaultdict(list)
    outgoing: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        incoming[edge["target"]].append(edge["source"])
        outgoing[edge["source"]].append(edge["target"])

    for _ in range(iterations):
        authorities = {node: sum(hubs[src] for src in incoming[node]) for node in nodes}
        auth_norm = math.sqrt(sum(value * value for value in authorities.values())) or 1.0
        authorities = {node: value / auth_norm for node, value in authorities.items()}

        hubs = {node: sum(authorities[target] for target in outgoing[node]) for node in nodes}
        hub_norm = math.sqrt(sum(value * value for value in hubs.values())) or 1.0
        hubs = {node: value / hub_norm for node, value in hubs.items()}
    return hubs, authorities


def build_report(payload: dict) -> dict:
    settings = CrawlSettings(
        seeds=payload.get("seeds", []),
        max_pages=max(1, min(int(payload.get("max_pages", 40)), 150)),
        max_depth=max(0, min(int(payload.get("max_depth", 2)), 4)),
        same_domain=bool(payload.get("same_domain", True)),
        keywords=payload.get("keywords", []),
    )
    crawled = crawl(settings)
    nodes = crawled["nodes"]
    edges = crawled["edges"]
    pr = page_rank(nodes, edges)
    hubs, authorities = hits(nodes, edges)

    indegree = Counter(edge["target"] for edge in edges)
    outdegree = Counter()
    for edge in edges:
        outdegree[edge["source"]] += 1

    rows = []
    for node in nodes:
        rows.append(
            {
                "url": node,
                "domain": domain_of(node),
                "title": crawled["titles"].get(node, ""),
                "pagerank": pr.get(node, 0.0),
                "hub": hubs.get(node, 0.0),
                "authority": authorities.get(node, 0.0),
                "inbound_links": indegree[node],
                "outbound_links": outdegree[node],
                "status": "weak" if indegree[node] == 0 or outdegree[node] == 0 else "connected",
            }
        )
    rows.sort(key=lambda row: row["pagerank"], reverse=True)

    report_id = str(int(time.time() * 1000))
    report = {
        "id": report_id,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "settings": settings.__dict__,
        "stats": crawled["stats"],
        "rows": rows,
        "nodes": [
            {
                "id": row["url"],
                "label": domain_of(row["url"]),
                "pagerank": row["pagerank"],
                "hub": row["hub"],
                "authority": row["authority"],
                "status": row["status"],
            }
            for row in rows
        ],
        "edges": edges,
        "errors": crawled["errors"],
    }
    REPORTS[report_id] = report
    return report


def report_to_csv(report: dict) -> str:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(report["rows"][0].keys()) if report["rows"] else ["url"])
    writer.writeheader()
    writer.writerows(report["rows"])
    return output.getvalue()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/":
            self.serve_static("index.html", "text/html")
        elif path.startswith("/static/"):
            file_name = path.removeprefix("/static/")
            content_type = "text/css" if file_name.endswith(".css") else "application/javascript"
            self.serve_static(file_name, content_type)
        elif path.startswith("/api/export/"):
            self.export_report(path)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        if self.path != "/api/analyze":
            self.send_error(404)
            return
        length = int(self.headers.get("content-length", "0"))
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            report = build_report(payload)
            self.respond_json(report)
        except Exception as exc:
            self.respond_json({"error": str(exc)}, status=400)

    def serve_static(self, file_name: str, content_type: str) -> None:
        target = (STATIC_DIR / file_name).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.exists():
            self.send_error(404)
            return
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("content-type", f"{content_type}; charset=utf-8")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def export_report(self, path: str) -> None:
        _prefix, _api, _export, report_id, fmt = path.split("/", 4)
        report = REPORTS.get(report_id)
        if not report:
            self.send_error(404)
            return
        if fmt == "json":
            body = json.dumps(report, indent=2).encode("utf-8")
            content_type = "application/json"
        elif fmt == "csv":
            body = report_to_csv(report).encode("utf-8")
            content_type = "text/csv"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("content-type", f"{content_type}; charset=utf-8")
        self.send_header("content-disposition", f'attachment; filename="web-link-report-{report_id}.{fmt}"')
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def respond_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        return


def run(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        (ROOT / "server-startup-error.log").write_text(str(exc), encoding="utf-8")
        raise
