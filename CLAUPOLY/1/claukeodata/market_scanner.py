"""Market scanner với filter — standalone, không phụ thuộc polybotantigravity."""

import logging
import re
from datetime import datetime, timezone
from typing import Any

from polymarket_client import PolymarketClient

logger = logging.getLogger(__name__)

GAMMA_BASE = "https://gamma-api.polymarket.com"

# ── Filter config ──────────────────────────────────────────────────────────────
MIN_VOLUME_USD     = 500_000.0
MIN_LIQUIDITY_USD  = 10_000.0
MAX_DAYS           = 45
MIN_APR_PCT        = 20.0

WHITELIST_CATEGORIES = {
    "politics", "crypto", "cryptocurrency", "iran", "finance",
    "geopolitics", "tech", "economy", "pre-market", "other", "none",
}
EXCLUDED_CATEGORIES = {
    "sports", "esports", "culture", "weather", "mentions", "elections",
    "entertainment", "pop-culture", "celebrity", "music", "movies",
    "tv", "awards", "reality-tv", "gaming",
}
PREFERRED_CATEGORIES = {"iran", "crypto", "cryptocurrency", "politics", "geopolitics", "pre-market"}

BLACKLIST_KEYWORDS = [
    "messi", "ronaldo", "super bowl", "oscar", "grammy", "nba", "champions league",
    "mrbeast", "drake", "kendrick", "movie", "box office", "tiktok", "youtube views",
    "spotify", "billboard", "nfl", "nhl", "ufc", "premier league", "elon musk", "ryanair",
]

DIVERSITY_KEYWORDS = ["fed", "spacex", "interest", "microstrategy", "bitcoin", "rates", "puffpaw", "opensea"]

RESCUE_STOP_WORDS = {
    "will", "the", "be", "by", "in", "to", "of", "a", "an", "is", "and", "or",
    "this", "that", "it", "for", "on", "with", "at", "from", "what", "how",
    "before", "after", "than", "above", "below", "between", "yes", "no",
    "happen", "reach", "end", "higher", "lower", "hit", "win", "who", "which",
    "its", "not", "does", "day", "week", "market", "cap", "closing", "close",
    "price", "least", "most", "2024", "2025", "2026", "2027", "2028", "2029", "2030",
    "january", "february", "march", "april", "june", "july",
    "august", "september", "october", "november", "december",
    "year", "month", "quarter",
}


def _ensure_list(val: Any) -> list[Any]:
    import json
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:
            return []
    return val if isinstance(val, list) else []


class MarketScanner:
    def __init__(self, client: PolymarketClient) -> None:
        self.client = client

    async def scan(self) -> list[dict[str, Any]]:
        """Full scan: kéo tất cả markets theo whitelist categories, áp filter."""
        fetch_tags = [c for c in WHITELIST_CATEGORIES if c not in ("other", "none")]
        raw_data: list[Any] = []

        for cat in fetch_tags:
            offset = 0
            for _ in range(10):  # tối đa 1000 markets/category
                page = await self.client.get(
                    f"{GAMMA_BASE}/events",
                    params={"active": "true", "limit": 100, "offset": offset, "tag_slug": cat},
                )
                if not isinstance(page, list):
                    page = page.get("events", []) if isinstance(page, dict) else []
                if not page:
                    break
                for event in page:
                    event_slug = event.get("slug")
                    for m in event.get("markets", []):
                        tags = _ensure_list(m.get("tags", []))
                        tags.append({"slug": cat})
                        m["tags"] = tags
                        m["event_slug"] = event_slug
                        raw_data.append(m)
                if len(page) < 100:
                    break
                offset += 100

        # Deduplicate
        unique: dict[str, Any] = {}
        for m in raw_data:
            mid = m.get("id")
            if mid and mid not in unique:
                unique[mid] = m
        raw_data = list(unique.values())

        # Event-level volume aggregation (bracket markets)
        event_vol: dict[str, float] = {}
        for m in raw_data:
            ev = m.get("event_slug")
            if ev:
                vol = float(m.get("volume", m.get("volumeNum", 0)) or 0)
                event_vol[ev] = event_vol.get(ev, 0.0) + vol

        now = datetime.now(tz=timezone.utc)
        filtered: list[dict[str, Any]] = []
        days_rejected: list[dict[str, Any]] = []

        for item in raw_data:
            try:
                ev = item.get("event_slug", "")
                result = _process_market(item, now, event_volume=event_vol.get(ev, 0.0))
                if result:
                    filtered.append(result)
                else:
                    result2 = _process_market(item, now, ignore_days=True, event_volume=event_vol.get(ev, 0.0))
                    if result2:
                        days_rejected.append(result2)
            except Exception as e:
                logger.debug("skip %s: %s", item.get("id", "?"), e)

        # Relax volume nếu < 20 markets
        if len(filtered) < 20:
            seen = {m["market_id"] for m in filtered}
            for item in raw_data:
                try:
                    ev = item.get("event_slug", "")
                    result = _process_market(item, now, volume_override=MIN_VOLUME_USD * 0.3, event_volume=event_vol.get(ev, 0.0))
                    if result and result["market_id"] not in seen:
                        filtered.append(result)
                        seen.add(result["market_id"])
                except Exception:
                    pass

        # Keyword rescue cho pre-market bị loại vì days
        if filtered and days_rejected:
            premarket = [m for m in days_rejected if "pre-market" in m.get("tags", [])]
            if premarket:
                rescued = _keyword_rescue(filtered, premarket)
                filtered.extend(rescued)

        # Sort: preferred → safe plays → near-expiry → volume
        filtered.sort(key=lambda m: (
            0 if any(p in m.get("category", "") for p in PREFERRED_CATEGORIES) else 1,
            -int(m.get("is_safe_play", False)),
            m.get("hours_remaining", 9999) if m.get("hours_remaining", 9999) < 168 else 9999,
            -m.get("volume_usd", 0),
        ))

        logger.info("MarketScanner: %d markets passed filter", len(filtered))
        return filtered

    async def scan_single(self, event_slug: str, market_slugs: set[str] | None = None) -> list[dict[str, Any]]:
        """Deep dive: kéo 1 event cụ thể, bỏ qua filter."""
        raw = await self.client.get(f"{GAMMA_BASE}/events", params={"slug": event_slug})
        events = raw if isinstance(raw, list) else []
        if not events:
            return []
        event = events[0]
        now = datetime.now(tz=timezone.utc)
        filtered: list[dict[str, Any]] = []
        for item in event.get("markets", []):
            if market_slugs:
                slug = item.get("slug") or item.get("conditionId") or str(item.get("id"))
                if slug not in market_slugs:
                    continue
            if "tags" in event and "tags" not in item:
                item["tags"] = event["tags"]
            item["event_slug"] = event.get("slug") or event_slug
            try:
                result = _process_market(item, now, ignore_all=True)
                if result:
                    filtered.append(result)
            except Exception as e:
                logger.debug("skip single %s: %s", item.get("id", "?"), e)
        return filtered


def _process_market(
    item: dict[str, Any],
    now: datetime,
    ignore_all: bool = False,
    ignore_days: bool = False,
    volume_override: float | None = None,
    event_volume: float = 0.0,
) -> dict[str, Any] | None:
    tags_raw = _ensure_list(item.get("tags", []))
    tags_lower = {
        str(t.get("slug", t.get("label", ""))).lower() if isinstance(t, dict) else str(t).lower()
        for t in tags_raw
    }
    primary_cat = next((t for t in tags_lower if t in WHITELIST_CATEGORIES), "other")

    is_closed = bool(item.get("closed", False))
    is_active = bool(item.get("active", True))
    accepting = bool(item.get("acceptingOrderBookActivity", True))
    uma = str(item.get("umaResolutionStatus", "")).lower()
    uma_list = [str(s).lower() for s in (item.get("umaResolutionStatuses") or [])]
    is_disputed = uma in ("proposed", "disputed", "resolved") or any(s in ("proposed", "disputed", "resolved") for s in uma_list)

    if ignore_all:
        if is_closed:
            return None
    else:
        if is_closed or not is_active or not accepting or is_disputed:
            return None
        if any(t in EXCLUDED_CATEGORIES for t in tags_lower):
            return None
        if not any(t in WHITELIST_CATEGORIES for t in tags_lower):
            return None

    title_lower = str(item.get("question", item.get("title", ""))).lower()
    if not ignore_all and any(kw in title_lower for kw in BLACKLIST_KEYWORDS):
        return None

    volume = float(item.get("volume", item.get("volumeNum", 0)) or 0)
    min_vol = volume_override if volume_override is not None else MIN_VOLUME_USD
    if not ignore_all and max(volume, event_volume) < min_vol:
        return None

    liquidity = float(item.get("liquidity", 0) or 0)
    if not ignore_all and liquidity < MIN_LIQUIDITY_USD:
        return None

    outcomes_raw = _ensure_list(item.get("outcomes", []) or [])
    outcome_prices = _ensure_list(item.get("outcomePrices", []) or [])
    tokens = _ensure_list(item.get("tokens") or item.get("clobTokenIds") or [])
    if len(outcomes_raw) < 2 or len(outcome_prices) < 2:
        return None

    outcomes_data = []
    for i, name in enumerate(outcomes_raw):
        price = float(outcome_prices[i]) if i < len(outcome_prices) else 0.5
        token_id = str(tokens[i]) if i < len(tokens) else f"{item['id']}-{i}"
        outcomes_data.append({"token_id": token_id, "name": str(name), "price": price})

    end_date_str = item.get("endDate", "")
    hours_remaining = 9999.0
    if end_date_str:
        try:
            end_dt = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
            hours_remaining = max(0.0, (end_dt - now).total_seconds() / 3600)
        except Exception:
            pass

    if not ignore_all and hours_remaining <= 0:
        return None

    is_premarket = "pre-market" in tags_lower
    is_diversity = any(k in title_lower for k in DIVERSITY_KEYWORDS)
    max_hours = MAX_DAYS * 24.0

    if not ignore_all and hours_remaining > max_hours:
        if is_diversity and hours_remaining <= 2160.0:
            pass
        elif not ignore_days and not is_premarket:
            return None

    has_edge = False
    safe_hours = max(hours_remaining, 0.1)
    for o in outcomes_data:
        p = o["price"]
        if 0.02 <= p <= 0.98:
            has_edge = True
            break
        if 0.05 <= p <= 0.60:
            apr = ((1.0 - p) / p) * (8760.0 / safe_hours) * 100
            if apr > MIN_APR_PCT:
                has_edge = True
                break
    if not ignore_all and not has_edge:
        return None

    is_safe_play = False
    safe_play_return = 0.0
    for o in outcomes_data:
        if o["price"] >= 0.90 and hours_remaining <= 48 and liquidity >= 5000:
            is_safe_play = True
            safe_play_return = round((1.0 - o["price"]) * 100, 1)

    slug = item.get("slug") or item.get("conditionId") or item["id"]
    event_slug = item.get("event_slug")
    url = f"https://polymarket.com/event/{event_slug}/{slug}" if event_slug and event_slug != slug else f"https://polymarket.com/event/{slug}"

    return {
        "market_id": str(item["id"]),
        "slug": slug,
        "title": str(item.get("question", item.get("title", ""))),
        "question": str(item.get("question", "")),
        "category": primary_cat,
        "tags": list(tags_lower),
        "volume_usd": volume,
        "event_volume_usd": round(event_volume, 2),
        "liquidity_usd": liquidity,
        "url": url,
        "outcomes": outcomes_data,
        "end_date": end_date_str,
        "hours_remaining": round(hours_remaining, 1),
        "is_safe_play": is_safe_play,
        "safe_play_return_pct": safe_play_return,
        "scanned_at": now.isoformat(),
        "rescued": False,
    }


def _keyword_rescue(passed: list[dict[str, Any]], rejected: list[dict[str, Any]], min_matches: int = 2) -> list[dict[str, Any]]:
    hot: set[str] = set()
    for m in passed:
        title = re.sub(r"[?!.,;:'\"()\[\]\-$%]", " ", m.get("title", "").lower())
        hot.update(w for w in title.split() if len(w) >= 3 and w not in RESCUE_STOP_WORDS)

    passed_ids = {m["market_id"] for m in passed}
    rescued = []
    for m in rejected:
        if m["market_id"] in passed_ids:
            continue
        title = re.sub(r"[?!.,;:'\"()\[\]\-$%]", " ", m.get("title", "").lower())
        words = [w for w in title.split() if len(w) >= 3 and w not in RESCUE_STOP_WORDS]
        matches = [w for w in words if w in hot]
        if len(matches) >= min_matches:
            m["rescued"] = True
            m["rescue_reason"] = f"keyword_crosslink ({len(matches)} matches: {matches[:5]})"
            rescued.append(m)
    return rescued
