"""News scanner — RSS, Telegram, Nitter, Google News. Standalone."""

import logging
import re
from datetime import datetime, timezone
from typing import Any

import feedparser
import httpx

logger = logging.getLogger(__name__)

RSS_FEEDS: dict[str, str] = {
    "BBC World":          "https://feeds.bbci.co.uk/news/world/rss.xml",
    "Al Jazeera":         "https://www.aljazeera.com/xml/rss/all.xml",
    "France 24":          "https://www.france24.com/en/rss",
    "Guardian World":     "https://www.theguardian.com/world/rss",
    "CNN Top Stories":    "https://rss.cnn.com/rss/cnn_topstories.rss",
    "UN News":            "https://news.un.org/feed/subscribe/en/news/all/feed/rss.xml",
    "Middle East Eye":    "https://www.middleeasteye.net/rss",
    "Iran International": "https://www.iranintl.com/en/rss",
    "Politico":           "https://rss.politico.com/politics-news.xml",
    "The Hill":           "https://thehill.com/feed/",
    "NPR":                "https://feeds.npr.org/1001/rss.xml",
    "Axios":              "https://api.axios.com/feed/",
    "CoinTelegraph":      "https://cointelegraph.com/rss",
    "CoinDesk":           "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Foreign Policy":     "https://foreignpolicy.com/feed/",
    "IAEA":               "https://www.iaea.org/feeds/topstories.xml",
}

TELEGRAM_CHANNELS = [
    "wfwitness", "vnwallstreet", "cryptocurrency_media", "BWEnews",
    "bricsnews", "worldnews", "quantin", "thedailyaivn",
    "intelslava", "DDGeopolitics", "wublockchainenglish", "PoliticFinance",
]

NITTER_ACCOUNTS = [
    "WarMonitors", "sentdefender", "Faytuks", "spectatorindex",
    "TheStudyofWar", "visegrad24", "Osinttechnical", "Osint613",
    "Reuters", "ReutersWorld", "BBCBreaking", "AP", "FT",
    "WSJ", "WSJmarkets", "CNBC", "AJEnglish", "FNCGlobalNews",
    "TheEconomist", "nytimesworld", "business", "DBNewswire",
    "coindesk", "Cointelegraph", "AltcoinDaily", "WatcherGuru",
    "whale_alert", "LarkDavis", "saylor",
]

NITTER_INSTANCES = [
    "https://nitter.net",
    "https://nitter.poast.org",
    "https://nitter.1d4.us",
]

GNEWS_RSS = "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"

_NITTER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}

_GNEWS_STOP_WORDS = {
    "will", "the", "be", "by", "in", "to", "of", "a", "an", "is",
    "and", "or", "what", "how", "when", "before", "after", "happen",
    "reach", "end", "who", "which", "than",
}


class NewsScanner:
    def __init__(self) -> None:
        self._http = httpx.AsyncClient(timeout=15.0, follow_redirects=True)

    async def close(self) -> None:
        await self._http.aclose()

    async def scan(self, markets: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        import asyncio
        all_news: list[dict[str, Any]] = []

        all_news.extend(await self._fetch_rss())
        all_news.extend(await self._fetch_telegram())
        all_news.extend(await self._fetch_nitter())

        if markets:
            seen_queries: set[str] = set()
            for m in markets:
                title = m.get("title", "")
                if not title:
                    continue
                clean = re.sub(r'[^a-zA-Z0-9\s-]', ' ', title)
                words = [w for w in clean.split() if w.lower() not in _GNEWS_STOP_WORDS and len(w) > 2]
                kw = " ".join(words[:4]).strip()
                if kw and kw not in seen_queries:
                    seen_queries.add(kw)
                    all_news.extend(await self._fetch_google_news(kw))
                    await asyncio.sleep(0.3)

        logger.info("NewsScanner: %d items total", len(all_news))
        return all_news

    async def _fetch_rss(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for name, url in RSS_FEEDS.items():
            try:
                r = await self._http.get(url)
                if r.status_code != 200:
                    continue
                feed = feedparser.parse(r.text)
                for entry in feed.entries[:15]:
                    items.append({
                        "source": name, "type": "rss",
                        "title": entry.get("title", ""),
                        "summary": entry.get("summary", entry.get("description", ""))[:500],
                        "url": entry.get("link", ""),
                        "published": entry.get("published", ""),
                        "fetched_at": datetime.now(tz=timezone.utc).isoformat(),
                    })
            except Exception as e:
                logger.debug("RSS failed %s: %s", name, e)
        return items

    async def _fetch_telegram(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for channel in TELEGRAM_CHANNELS:
            try:
                r = await self._http.get(f"https://t.me/s/{channel}")
                if r.status_code != 200:
                    continue
                items.extend(_parse_telegram_html(r.text, channel)[-10:])
            except Exception as e:
                logger.debug("Telegram failed %s: %s", channel, e)
        return items

    async def _fetch_nitter(self) -> list[dict[str, Any]]:
        import asyncio
        items: list[dict[str, Any]] = []
        for account in NITTER_ACCOUNTS:
            for base in NITTER_INSTANCES:
                try:
                    r = await self._http.get(f"{base}/{account}/rss", headers=_NITTER_HEADERS, timeout=8.0)
                    if r.status_code != 200:
                        continue
                    feed = feedparser.parse(r.text)
                    for entry in feed.entries[:8]:
                        link = entry.get("link", "").replace(base.replace("https://", ""), "x.com")
                        items.append({
                            "source": f"X/Nitter (@{account})", "type": "nitter",
                            "title": entry.get("title", ""),
                            "summary": entry.get("summary", "")[:500],
                            "url": link,
                            "published": entry.get("published", ""),
                            "fetched_at": datetime.now(tz=timezone.utc).isoformat(),
                        })
                    break
                except Exception as e:
                    logger.debug("Nitter failed @%s via %s: %s", account, base, e)
            await asyncio.sleep(0.2)
        return items

    async def _fetch_google_news(self, query: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        try:
            r = await self._http.get(GNEWS_RSS.format(query=query.replace(" ", "+")))
            if r.status_code != 200:
                return items
            feed = feedparser.parse(r.text)
            for entry in feed.entries[:10]:
                items.append({
                    "source": f"Google News ({query})", "type": "search",
                    "title": entry.get("title", ""),
                    "summary": entry.get("summary", "")[:500],
                    "url": entry.get("link", ""),
                    "published": entry.get("published", ""),
                    "fetched_at": datetime.now(tz=timezone.utc).isoformat(),
                })
        except Exception as e:
            logger.debug("Google News failed '%s': %s", query, e)
        return items


def _parse_telegram_html(html: str, channel: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    pattern = r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>'
    for match in re.findall(pattern, html, re.DOTALL):
        clean = re.sub(r'<[^>]+>', '', match).strip()
        if len(clean) < 20:
            continue
        items.append({
            "source": f"Telegram @{channel}", "type": "telegram",
            "title": clean[:120],
            "summary": clean[:500],
            "url": f"https://t.me/{channel}",
            "published": "",
            "fetched_at": datetime.now(tz=timezone.utc).isoformat(),
        })
    return items
