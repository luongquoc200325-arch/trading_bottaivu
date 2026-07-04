"""
Bước 1: Kéo data từ Polymarket về raw_poly_data.json
Chạy: python fetch_data.py                        → full scan (tất cả markets theo filter)
Chạy: python fetch_data.py <url1> <url2> ...      → deep dive vào market cụ thể
"""

import asyncio
import json
import os
import sys
import time
import urllib.parse
from datetime import datetime, timezone

os.environ['PYTHONIOENCODING'] = 'utf-8'
try:
    sys.stdout.reconfigure(encoding='utf-8')
except AttributeError:
    pass

# Thêm thư mục này vào path để import local modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from polymarket_client import PolymarketClient
from market_scanner import MarketScanner
from news_scanner import NewsScanner


def _extract_slugs(raw: str) -> tuple[str, str | None]:
    parsed = urllib.parse.urlparse(raw)
    parts = [p for p in parsed.path.split('/') if p]
    if parts and parts[0] == "event":
        return (parts[1] if len(parts) > 1 else raw), (parts[2] if len(parts) > 2 else None)
    return (parts[-1] if parts else raw), None


async def main() -> None:
    print("=" * 50)
    print("   POLYMARKET DATA FETCHER")
    print("=" * 50)

    client = PolymarketClient()
    market_scanner = MarketScanner(client)
    news_scanner = NewsScanner()

    args = sys.argv[1:]
    all_markets: list[dict] = []

    # ── Kéo markets ──────────────────────────────────────
    if args:
        print(f"[*] Deep Dive: {len(args)} URL/slug...")
        event_map: dict[str, set[str]] = {}
        for a in args:
            event_slug, market_slug = _extract_slugs(a)
            if event_slug not in event_map:
                event_map[event_slug] = set()
            if market_slug:
                event_map[event_slug].add(market_slug)

        for event_slug, market_slugs in event_map.items():
            print(f"    -> Event: {event_slug}")
            markets = await market_scanner.scan_single(event_slug, market_slugs or None)
            all_markets.extend(markets)

        # Deduplicate
        seen: set[str] = set()
        deduped = []
        for m in all_markets:
            mid = m.get("market_id", "")
            if mid not in seen:
                seen.add(mid)
                deduped.append(m)
        all_markets = deduped
    else:
        print("[*] Full Scan...")
        all_markets = await market_scanner.scan()

    print(f"[+] {len(all_markets)} markets")
    if not all_markets:
        print("[-] Không có market nào. Kết thúc.")
        client.close()
        await news_scanner.close()
        return

    # ── Kéo news ─────────────────────────────────────────
    print(f"[*] Kéo tin tức cho {len(all_markets)} markets...")
    news = await news_scanner.scan(markets=all_markets)
    print(f"[+] {len(news)} tin tức")
    await news_scanner.close()

    # ── Kéo CLOB order book ──────────────────────────────
    print("[*] Kéo CLOB order book...")
    clob_books: dict[str, dict] = {}
    for idx, m in enumerate(all_markets, 1):
        market_id = m.get("market_id", "")
        clob_books[market_id] = {}
        print(f"    [{idx}/{len(all_markets)}] {m.get('title', '')[:50]}...")
        for outcome in m.get("outcomes", []):
            token_id = outcome.get("token_id", "")
            name = outcome.get("name", "").lower()
            if token_id:
                book = client.get_clob_book(token_id)
                if book:
                    clob_books[market_id][name] = {
                        "token_id": token_id,
                        "asks": book.get("asks", []),
                        "bids": book.get("bids", []),
                    }
                time.sleep(0.05)

    client.close()

    # ── Lưu output ───────────────────────────────────────
    output = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "markets": all_markets,
        "news": news,
        "clob_books": clob_books,
    }

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raw_poly_data.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("=" * 50)
    print(f"[OK] Lưu xong: {out_path}")
    print(f"     Markets : {len(all_markets)}")
    print(f"     Tin tức : {len(news)}")
    print(f"     CLOB    : {len(clob_books)}")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
