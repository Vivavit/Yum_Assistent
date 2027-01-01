"""
Web search tool using DDGS backends with HTTP fallbacks for Yum.
"""

import html
import json
import re
import urllib.parse
import requests
from ddgs import DDGS

_last_search_results: list = []


def _clean_html_snippet(raw_text: str) -> str:
    """Strip HTML tags and decode entities from fallback API snippets."""
    no_tags = re.sub(r"<[^>]+>", "", raw_text or "")
    return html.unescape(" ".join(no_tags.split()))


def _fallback_wikipedia_search(query: str, max_results: int = 5) -> list:
    """Fallback to Wikipedia Search API when web search scrapers fail or rate-limit."""
    try:
        resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "format": "json",
                "srlimit": max_results,
            },
            headers={"User-Agent": "YumAI/1.0"},
            timeout=8,
        )
        if resp.status_code != 200:
            return []
        hits = resp.json().get("query", {}).get("search", [])
        results = []
        for item in hits[:max_results]:
            title = (item.get("title") or "").strip()
            snippet = _clean_html_snippet(item.get("snippet") or "")
            if title:
                url_title = title.replace(" ", "_")
                results.append({
                    "title": title,
                    "url": f"https://en.wikipedia.org/wiki/{url_title}",
                    "snippet": snippet,
                })
        return results
    except Exception:
        return []


def _fallback_ddg_instant(query: str) -> list:
    """Fallback to DuckDuckGo Instant Answer JSON endpoint for topic summaries."""
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            headers={"User-Agent": "YumAI/1.0"},
            timeout=8,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        results = []
        abstract = (data.get("AbstractText") or "").strip()
        if abstract:
            results.append({
                "title": (data.get("Heading") or query).strip(),
                "url": (data.get("AbstractURL") or "").strip(),
                "snippet": abstract,
            })
        for topic in data.get("RelatedTopics", [])[:4]:
            if isinstance(topic, dict) and topic.get("Text"):
                results.append({
                    "title": query,
                    "url": (topic.get("FirstURL") or "").strip(),
                    "snippet": topic["Text"].strip(),
                })
        return results
    except Exception:
        return []


def web_search(query: str) -> str:
    """
    Search the web for current information.
    Tries resilient DDGS backends first, then falls back to Wikipedia/DDG Instant Answer APIs.
    """
    if not isinstance(query, str) or not query.strip():
        return "I need a search query."

    query = query.strip()
    results = []
    last_error = None

    for backend in ("duckduckgo", "yahoo", "brave", "auto"):
        try:
            search_results = DDGS().text(query, max_results=5, backend=backend)
            for result in search_results:
                title = (result.get("title") or "").strip()
                body = (result.get("body") or "").strip()
                href = (result.get("href") or "").strip()
                if title or body:
                    results.append({
                        "title": title,
                        "url": href,
                        "snippet": body,
                    })
            if results:
                break
        except Exception as error:
            last_error = error
            continue

    if not results:
        results = _fallback_ddg_instant(query)
    if not results:
        results = _fallback_wikipedia_search(query, max_results=5)

    if not results:
        if last_error:
            return f"Web search failed: {last_error}"
        return "I couldn't find anything useful."

    global _last_search_results
    _last_search_results = list(results)
    return json.dumps(results, ensure_ascii=False, indent=2)


def open_search_result(index: int = 1) -> str:
    """Open the 1-based result from the most recent web_search in the user's browser."""
    if not _last_search_results:
        return "I don't have any recent search results yet. Search for something first!"
    try:
        idx = int(index)
    except (TypeError, ValueError):
        idx = 1
    if not (1 <= idx <= len(_last_search_results)):
        return f"Please pick a result number between 1 and {len(_last_search_results)}."
    item = _last_search_results[idx - 1]
    url = (item.get("url") or "").strip()
    title = (item.get("title") or url).strip()
    if not url:
        return f"Result #{idx} ({title}) doesn't have a valid link."
    from tools.browser_tools import open_website

    res = open_website(url)
    return f"Opened result #{idx}: {title} ({url}). {res}"


def research_in_browser(topic: str, open_top_result: bool = True) -> str:
    """Search a topic, open the top result (or search page) visibly in the browser, and return a summary."""
    clean_topic = (topic or "").strip()
    if not clean_topic:
        return "I need a topic to research."

    raw_search = web_search(clean_topic)
    results = list(_last_search_results)
    opened_url = ""
    open_status = ""

    if open_top_result:
        from tools.browser_tools import open_website

        top_url = next((str(r.get("url") or "").strip() for r in results if r.get("url")), "")
        opened_url = top_url or f"https://www.google.com/search?q={urllib.parse.quote_plus(clean_topic)}"
        open_status = open_website(opened_url)

    top_items = [
        {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("snippet", "")[:240]}
        for r in results[:3]
    ]
    payload = {
        "topic": clean_topic,
        "opened_url": opened_url,
        "browser_status": open_status,
        "results": top_items if top_items else raw_search,
        "next_step_hint": (
            "Summarize the key takeaways briefly and ask the user if they just want to learn about it "
            "or want to turn it into a YouTube video / script."
        ),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


_CRYPTO_ALIASES = {
    "btc": "bitcoin",
    "bitcoin": "bitcoin",
    "eth": "ethereum",
    "ethereum": "ethereum",
    "sol": "solana",
    "solana": "solana",
    "doge": "dogecoin",
    "dogecoin": "dogecoin",
    "xrp": "ripple",
    "ripple": "ripple",
    "ada": "cardano",
    "cardano": "cardano",
    "bnb": "binancecoin",
    "usdt": "tether",
    "ton": "the-open-network",
    "avax": "avalanche-2",
    "matic": "matic-network",
}


def get_crypto_price(symbol: str = "bitcoin") -> str:
    """Fetch live USD cryptocurrency price and 24h change from CoinGecko (no API key required)."""
    raw = str(symbol or "bitcoin").strip().lower()
    coin_id = _CRYPTO_ALIASES.get(raw, raw.replace(" ", "-"))
    try:
        resp = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={
                "ids": coin_id,
                "vs_currencies": "usd",
                "include_24hr_change": "true",
                "include_market_cap": "true",
            },
            headers={"User-Agent": "YumAssistant/1.0"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        entry = data.get(coin_id)
        if not isinstance(entry, dict) or "usd" not in entry:
            return f"Couldn't find live price data for '{symbol}'."
        price = float(entry["usd"])
        chg = entry.get("usd_24h_change")
        mcap = entry.get("usd_market_cap")
        parts = [f"{coin_id.replace('-', ' ').title()}: ${price:,.2f} USD"]
        if isinstance(chg, (int, float)):
            parts.append(f"24h: {chg:+.2f}%")
        if isinstance(mcap, (int, float)) and mcap > 0:
            parts.append(f"Market Cap: ${mcap / 1e9:,.1f}B")
        return " | ".join(parts)
    except Exception as err:
        return f"Couldn't fetch live crypto price for '{symbol}': {err}"
