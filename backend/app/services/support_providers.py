"""Optional providers. Only curated topic labels and article text leave SmartResolve."""
from functools import lru_cache
import json
import os
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import httpx

DOMAINS = frozenset({
    "oneit.charlotte.edu", "services.help.charlotte.edu", "dpl.charlotte.edu",
    "ninernet.charlotte.edu", "canvas.charlotte.edu", "support.microsoft.com",
    "support.zoom.com", "support.apple.com", "support.google.com",
    "community.canvaslms.com", "community.instructure.com", "support.respondus.com", "duo.com", "guide.duo.com",
    "www.extron.com", "media.extron.com", "www.crestron.com", "docs.crestron.com",
})
_lock = Lock()
_last_call = {}


def permit(provider, interval):
    now = monotonic()
    with _lock:
        if provider in _last_call and now - _last_call[provider] < interval:
            return False
        _last_call[provider] = now
        return True


def official_url(url):
    if not isinstance(url, str) or any(ord(char) < 33 or char == "\\" for char in url):
        return False
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == "https" and parsed.hostname in DOMAINS and
                parsed.port in (443, None) and parsed.username is None and parsed.password is None)
    except ValueError:
        return False


def generated_plan(article, platform=None):
    key = os.getenv("SMARTRESOLVE_OPENAI_API_KEY")
    model = os.getenv("SMARTRESOLVE_OPENAI_MODEL")
    if not key or not model or not permit("model", .5):
        return None
    try:
        response = httpx.post(
            "https://api.openai.com/v1/responses", headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "store": False, "max_output_tokens": 250,
                  "instructions": ("Build a troubleshooting plan from the approved steps. Return only a JSON array "
                                   "of step indexes in useful order. Include every index exactly once. "
                                   "Put the best diagnostic first. Do not add advice or citations."),
                  "input": json.dumps({"topic": article["title"], "platform": platform,
                                      "steps": dict(enumerate(article["steps"])),
                                      "sources": article["source_links"]})},
            timeout=4, follow_redirects=False, trust_env=False,
        )
        response.raise_for_status()
        items = response.json()["output"]
        answer = next(part["text"] for item in items if item.get("type") == "message"
                      for part in item["content"] if part.get("type") == "output_text")
        order = json.loads(answer)
        if isinstance(order, list) and all(type(index) is int for index in order):
            if sorted(order) == list(range(len(article["steps"]))):
                # Security actions retain their safety-first order.
                return article["steps"] if article["category"] == "Security" else [article["steps"][index] for index in order]
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError, StopIteration):
        pass
    return None


@lru_cache(maxsize=128)
def search_official(topic, window):
    key = os.getenv("SMARTRESOLVE_BRAVE_SEARCH_API_KEY")
    if not key or not permit("search", 1):
        return ()
    # The query is a curated topic, never raw chat, a room, an identity, or a chat ID.
    scope = " OR ".join(f"site:{domain}" for domain in sorted(DOMAINS))
    try:
        response = httpx.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={"X-Subscription-Token": key},
            params={"q": f'{topic} ({scope})', "count": 5},
            timeout=3, follow_redirects=False, trust_env=False,
        )
        response.raise_for_status()
        # No server-side fetch of result URLs or use of snippets as instructions.
        return tuple({"title": row["title"][:180], "url": row["url"]}
                     for row in response.json().get("web", {}).get("results", [])
                     if isinstance(row.get("title"), str) and official_url(row.get("url")))
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError):
        return ()


def supplemental_sources(article):
    known = {source["url"] for source in article["source_links"]}
    return [source for source in search_official(article["title"], int(monotonic() // 900))
            if source["url"] not in known][:2]
