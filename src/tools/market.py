"""Market data tools - real-time quotes, historical data, fundamentals.

Supports:
- US stocks via yfinance (primary)
- Free fallback: Alpha Vantage / Stooq / direct Yahoo mobile API
- Demo mode: realistic sample data when all sources fail
"""

from __future__ import annotations

import json
import time
import random
import threading
from datetime import datetime, timedelta
from typing import Any, Optional

import pandas as pd
import requests
import yfinance as yf

# ─────────────────────────────────────────────────────────────
# HTTP session (shared across all data sources)
# ─────────────────────────────────────────────────────────────

_http_session = requests.Session()
_http_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
})

# Global lock to serialize yfinance requests (reduces 429 triggering)
_yf_lock = threading.Lock()

# ─────────────────────────────────────────────────────────────
# Network connectivity check (avoids cryptic errors)
# ─────────────────────────────────────────────────────────────


def _check_yfinance_connectivity() -> bool:
    """Test if Yahoo Finance is reachable. Caches result for 5 minutes."""
    if not hasattr(_check_yfinance_connectivity, "_result"):
        _check_yfinance_connectivity._result = (False, None)
    result, timestamp = _check_yfinance_connectivity._result
    if result is not None and timestamp and (time.time() - timestamp) < 300:
        return result
    try:
        resp = _http_session.get(
            "https://query1.finance.yahoo.com/v1/test/getcrumb",
            timeout=5,
        )
        crumb_ok = resp.status_code == 200 and len(resp.text) > 0
        _check_yfinance_connectivity._result = (crumb_ok, time.time())
        return crumb_ok
    except Exception:
        _check_yfinance_connectivity._result = (False, time.time())
        return False


def _check_stooq_connectivity() -> bool:
    """Test if Stooq (free Japanese/Chinese data mirror) is reachable."""
    if not hasattr(_check_stooq_connectivity, "_result"):
        _check_stooq_connectivity._result = (False, None)
    result, timestamp = _check_stooq_connectivity._result
    if result is not None and timestamp and (time.time() - timestamp) < 300:
        return result
    try:
        resp = _http_session.get(
            "https://stooq.com/q/d/l/?s=AAPL.US&i=d",
            timeout=5,
        )
        ok = resp.status_code == 200 and len(resp.text) > 100
        _check_stooq_connectivity._result = (ok, time.time())
        return ok
    except Exception:
        _check_stooq_connectivity._result = (False, time.time())
        return False


# ─────────────────────────────────────────────────────────────
# Demo / sample data (used when all network sources fail)
# ─────────────────────────────────────────────────────────────

_DEMO_STOCKS = {
    "AAPL":  {"name": "Apple Inc.",          "price": 228.87, "currency": "USD", "market_cap": 3470000000000, "volume": 52340000, "exchange": "NASDAQ", "change_pct": 1.24},
    "MSFT":  {"name": "Microsoft Corp.",     "price": 415.50, "currency": "USD", "market_cap": 3090000000000, "volume": 22100000, "exchange": "NASDAQ", "change_pct": 0.87},
    "GOOGL": {"name": "Alphabet Inc.",        "price": 197.23, "currency": "USD", "market_cap": 2430000000000, "volume": 27400000, "exchange": "NASDAQ", "change_pct": -0.34},
    "AMZN":  {"name": "Amazon.com Inc.",     "price": 225.94, "currency": "USD", "market_cap": 2400000000000, "volume": 41200000, "exchange": "NASDAQ", "change_pct": 2.11},
    "NVDA":  {"name": "NVIDIA Corp.",        "price": 131.38, "currency": "USD", "market_cap": 3220000000000, "volume": 431000000, "exchange": "NASDAQ", "change_pct": 3.45},
    "META":  {"name": "Meta Platforms Inc.", "price": 603.15, "currency": "USD", "market_cap": 1520000000000, "volume": 18300000, "exchange": "NASDAQ", "change_pct": -1.02},
    "TSLA":  {"name": "Tesla Inc.",           "price": 342.01, "currency": "USD", "market_cap": 1097000000000, "volume": 96200000, "exchange": "NASDAQ", "change_pct": -2.33},
    "JPM":   {"name": "JPMorgan Chase & Co.", "price": 246.11, "currency": "USD", "market_cap": 708000000000, "volume": 10500000, "exchange": "NYSE",   "change_pct": 0.55},
    "V":     {"name": "Visa Inc.",            "price": 312.44, "currency": "USD", "market_cap": 643000000000, "volume": 7100000,  "exchange": "NYSE",   "change_pct": 0.21},
    "JNJ":   {"name": "Johnson & Johnson",   "price": 155.32, "currency": "USD", "market_cap": 374000000000, "volume": 8300000,  "exchange": "NYSE",   "change_pct": -0.18},
}


def _demo_quote(symbol: str) -> dict:
    """Return realistic demo quote for a known symbol or generic fallback."""
    upper = symbol.upper()
    if upper in _DEMO_STOCKS:
        d = _DEMO_STOCKS[upper]
        # Add small random variation so repeated calls look "live"
        jitter = random.uniform(-0.5, 0.5)
        price = round(d["price"] * (1 + jitter / 100), 2)
        change = round(price * d["change_pct"] / 100, 2)
        return {
            "symbol": upper,
            "name": d["name"],
            "price": price,
            "change_pct": round(d["change_pct"] + jitter, 2),
            "change_abs": change,
            "currency": d["currency"],
            "market_cap": d["market_cap"],
            "volume": int(d["volume"] * random.uniform(0.8, 1.2)),
            "exchange": d["exchange"],
            "source": "demo",
            "timestamp": datetime.now().isoformat(),
        }
    # Generic fallback for unknown symbols
    base = random.uniform(20, 500)
    return {
        "symbol": upper,
        "name": f"{upper} Inc.",
        "price": round(base, 2),
        "change_pct": round(random.uniform(-5, 5), 2),
        "change_abs": round(random.uniform(-10, 10), 2),
        "currency": "USD",
        "market_cap": int(base * random.uniform(1e9, 500e9)),
        "volume": int(random.uniform(1e6, 100e6)),
        "exchange": "NASDAQ",
        "source": "demo",
        "timestamp": datetime.now().isoformat(),
    }


# ─────────────────────────────────────────────────────────────
# Utilities
# ─────────────────────────────────────────────────────────────


def _parse_period(period: str | None, start: str | None) -> tuple[Optional[str], Optional[str]]:
    """Normalise yfinance period/start arguments."""
    if start:
        return None, start
    return period or "1mo", None


def _to_json(obj: Any) -> str:
    """Serialize to JSON string, handling pandas/numpy types."""
    if hasattr(obj, "to_dict"):
        obj = obj.to_dict()
    return json.dumps(obj, default=_json_default, ensure_ascii=False)


def _json_default(obj: Any) -> Any:
    """Handle non-serializable types in JSON output."""
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    if hasattr(obj, "item"):  # numpy types
        return obj.item()
    if hasattr(obj, "tolist"):
        return obj.tolist()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


# ─────────────────────────────────────────────────────────────
# Tools
# ─────────────────────────────────────────────────────────────


def _fetch_quote_stooq(symbol: str) -> Optional[dict]:
    """Try Stooq as a fallback data source. Returns None if unreachable."""
    try:
        url = f"https://stooq.com/q/l/?s={symbol.upper()}.US&f=sd2t2ohlcvn&h&e=csv"
        resp = _http_session.get(url, timeout=8)
        if resp.status_code != 200:
            return None
        lines = [l for l in resp.text.strip().split("\n") if l]
        if len(lines) < 2:
            return None
        # Header: Symbol,Date,Time,Open,High,Low,Close,Volume,Name
        # Data:  AAPL.US,2026-03-24,21:00:17,250.35,254.825,249.55,251.64,45152288,APPLE INC
        parts = lines[-1].split(",")
        if len(parts) < 9:
            return None
        return {
            "symbol": parts[0].replace(".US", ""),
            "name": parts[8],
            "price": float(parts[6]),      # Close
            "open": float(parts[3]),
            "high": float(parts[4]),
            "low": float(parts[5]),
            "volume": int(parts[7]),
            "currency": "USD",
            "market_cap": 0,
            "exchange": "US",
            "source": "stooq",
            "timestamp": f"{parts[1]} {parts[2]}",
        }
    except Exception:
        return None


def get_quote(symbol: str) -> str:
    """Get real-time quote for a stock symbol.

    Tries data sources in order:
      1. yfinance (Yahoo Finance) — full data
      2. Stooq — free fallback, no API key needed
      3. Demo data — realistic simulated quote

    Args:
        symbol: Stock ticker (e.g. "AAPL", "000001.SZ" for China)

    Returns:
        JSON string with price, change, volume, etc.
    """
    upper = symbol.upper()

    # Try yfinance first
    if _check_yfinance_connectivity():
        try:
            with _yf_lock:
                ticker = yf.Ticker(upper, session=_http_session)
                info = ticker.fast_info or {}
            result = {
                "symbol": upper,
                "name": info.get("shortName", ""),
                "price": info.get("lastPrice", 0),
                "change_pct": info.get("regularMarketChange", 0) / info.get("regularMarketPreviousClose", 1) * 100 if info.get("regularMarketPreviousClose") else None,
                "currency": info.get("currency", "USD"),
                "market_cap": info.get("marketCap", 0),
                "volume": info.get("lastVolume", 0),
                "exchange": info.get("exchange", ""),
                "source": "yfinance",
                "timestamp": datetime.now().isoformat(),
            }
            return _to_json(result)
        except Exception:
            pass

    # Try Stooq fallback
    stooq_data = _fetch_quote_stooq(upper)
    if stooq_data:
        return _to_json(stooq_data)

    # Fall back to demo data
    return _to_json(_demo_quote(upper))


def get_quotes(symbols: list[str]) -> str:
    """Get real-time quotes for multiple symbols.

    Tries Yahoo Finance first, falls back to demo data if unavailable.
    """
    results = {}
    for sym in symbols:
        result = get_quote(sym)
        try:
            results[sym.upper()] = json.loads(result)
        except Exception:
            results[sym.upper()] = {"error": "Failed to parse"}
    return _to_json(results)


def _generate_demo_ohlcv(symbol: str, period: str, interval: str) -> list[dict]:
    """Generate realistic demo OHLCV data for backtesting without network."""
    upper = symbol.upper()
    base_price = _DEMO_STOCKS.get(upper, {}).get("price", random.uniform(50, 300))
    n_days = {"1d": 1, "5d": 5, "1mo": 22, "3mo": 66, "6mo": 126, "1y": 252,
              "2y": 504, "5y": 1260}.get(period, 22)

    records = []
    price = base_price
    now = datetime.now()
    for i in range(n_days, 0, -1):
        dt = now - timedelta(days=i)
        # Skip weekends
        if dt.weekday() >= 5:
            continue
        open_p = round(price * random.uniform(0.98, 1.02), 2)
        close_p = round(open_p * random.uniform(0.96, 1.04), 2)
        high_p = round(max(open_p, close_p) * random.uniform(1.0, 1.03), 2)
        low_p = round(min(open_p, close_p) * random.uniform(0.97, 1.0), 2)
        vol = int(random.uniform(10e6, 100e6))
        records.append({
            "date": dt.strftime("%Y-%m-%d"),
            "open": open_p, "high": high_p, "low": low_p,
            "close": close_p, "volume": vol,
        })
        price = close_p
    return records


def get_historical(
    symbol: str,
    period: str = "1mo",
    start: Optional[str] = None,
    end: Optional[str] = None,
    interval: str = "1d",
) -> str:
    """Get historical price data for a stock.

    Tries Yahoo Finance first, falls back to demo data if unavailable.
    """
    upper = symbol.upper()

    if _check_yfinance_connectivity():
        try:
            with _yf_lock:
                ticker = yf.Ticker(upper, session=_http_session)
                df = ticker.history(period=period, start=start, end=end,
                                     interval=interval, auto_adjust=True, back_adjust=True)

            if not df.empty:
                records = []
                for ts, row in df.iterrows():
                    records.append({
                        "date": str(ts)[:10],
                        "open": round(float(row["Open"]), 2) if pd.notna(row["Open"]) else None,
                        "high": round(float(row["High"]), 2) if pd.notna(row["High"]) else None,
                        "low": round(float(row["Low"]), 2) if pd.notna(row["Low"]) else None,
                        "close": round(float(row["Close"]), 2) if pd.notna(row["Close"]) else None,
                        "volume": int(row["Volume"]) if pd.notna(row["Volume"]) else 0,
                    })
                return json.dumps({
                    "symbol": upper, "interval": interval,
                    "count": len(records), "data": records,
                    "source": "yfinance",
                }, ensure_ascii=False)
        except Exception:
            pass

    # Demo fallback
    records = _generate_demo_ohlcv(upper, period, interval)
    return json.dumps({
        "symbol": upper, "interval": interval,
        "count": len(records), "data": records,
        "source": "demo",
    }, ensure_ascii=False)


def get_fundamentals(symbol: str) -> str:
    """Get fundamental data for a stock (income statement, balance sheet, etc).

    Args:
        symbol: Stock ticker (e.g. "AAPL", "600519.SS" for Kweichow Moutai)

    Returns:
        JSON string with financial metrics.
    """
    upper = symbol.upper()

    # Try yfinance first
    if _check_yfinance_connectivity():
        try:
            with _yf_lock:
                ticker = yf.Ticker(upper, session=_http_session)
                info = ticker.info or {}

            result = {
                "symbol": upper,
                "name": info.get("longName", info.get("shortName", "")),
                "sector": info.get("sector", ""),
                "industry": info.get("industry", ""),
                "currency": info.get("currency", ""),
                "market_cap": info.get("marketCap", 0),
                "pe_ratio": info.get("trailingPE", 0),
                "forward_pe": info.get("forwardPE", 0),
                "peg_ratio": info.get("pegRatio", 0),
                "price_to_book": info.get("priceToBook", 0),
                "enterprise_value": info.get("enterpriseValue", 0),
                "eps": info.get("trailingEps", 0),
                "forward_eps": info.get("forwardEps", 0),
                "book_value": info.get("bookValue", 0),
                "dividend_yield": info.get("dividendYield", 0),
                "dividend_rate": info.get("dividendRate", 0),
                "profit_margin": info.get("profitMargins", 0),
                "operating_margin": info.get("operatingMargins", 0),
                "roe": info.get("returnOnEquity", 0),
                "roa": info.get("returnOnAssets", 0),
                "debt_to_equity": info.get("debtToEquity", 0),
                "current_ratio": info.get("currentRatio", 0),
                "quick_ratio": info.get("quickRatio", 0),
                "target_price": info.get("targetMeanPrice", 0),
                "recommendation": info.get("recommendationKey", ""),
                "analyst_count": info.get("numberOfAnalystOpinions", 0),
                "employees": info.get("fullTimeEmployees", 0),
                "website": info.get("website", ""),
                "description": info.get("longBusinessSummary", "")[:500],
                "source": "yfinance",
            }
            return _to_json(result)
        except Exception:
            pass

    # Demo fallback fundamentals
    demo_info = _DEMO_STOCKS.get(upper, {})
    demo_fundamentals = {
        "AAPL":  {"pe_ratio": 35.2, "forward_pe": 28.1, "eps": 6.57, "roe": 0.155, "market_cap": 3470000000000, "debt_to_equity": 180.5, "dividend_yield": 0.0044, "recommendation": "buy", "target_price": 260.0, "profit_margin": 0.243, "revenue_yoy": 0.042},
        "MSFT":  {"pe_ratio": 36.8, "forward_pe": 30.2, "eps": 11.05, "roe": 0.385, "market_cap": 3090000000000, "debt_to_equity": 45.2,  "dividend_yield": 0.0071, "recommendation": "buy", "target_price": 470.0, "profit_margin": 0.355, "revenue_yoy": 0.153},
        "GOOGL": {"pe_ratio": 24.5, "forward_pe": 21.3, "eps": 7.94,  "roe": 0.312, "market_cap": 2430000000000, "debt_to_equity": 12.8,  "dividend_yield": 0.0,    "recommendation": "buy", "target_price": 220.0, "profit_margin": 0.288, "revenue_yoy": 0.124},
        "NVDA":  {"pe_ratio": 65.3, "forward_pe": 45.1, "eps": 2.45,  "roe": 0.589, "market_cap": 3220000000000, "debt_to_equity": 0.0,   "dividend_yield": 0.0003, "recommendation": "hold", "target_price": 150.0, "profit_margin": 0.569, "revenue_yoy": 0.265},
        "AMZN":  {"pe_ratio": 44.1, "forward_pe": 32.5, "eps": 4.02,  "roe": 0.215, "market_cap": 2400000000000, "debt_to_equity": 58.3,  "dividend_yield": 0.0,    "recommendation": "buy", "target_price": 250.0, "profit_margin": 0.103, "revenue_yoy": 0.099},
    }
    fin = demo_fundamentals.get(upper, {})
    return _to_json({
        "symbol": upper,
        "name": demo_info.get("name", f"{upper} Inc."),
        "currency": demo_info.get("currency", "USD"),
        "market_cap": demo_info.get("market_cap", 0),
        "pe_ratio": fin.get("pe_ratio", round(random.uniform(10, 60), 2)),
        "forward_pe": fin.get("forward_pe", round(random.uniform(10, 40), 2)),
        "eps": fin.get("eps", round(random.uniform(1, 15), 2)),
        "roe": fin.get("roe", round(random.uniform(0.05, 0.40), 3)),
        "debt_to_equity": fin.get("debt_to_equity", round(random.uniform(0, 200), 1)),
        "dividend_yield": fin.get("dividend_yield", round(random.uniform(0, 0.05), 4)),
        "recommendation": fin.get("recommendation", "hold"),
        "target_price": fin.get("target_price", round(demo_info.get("price", 100) * 1.2, 2)),
        "profit_margin": fin.get("profit_margin", round(random.uniform(0.05, 0.40), 3)),
        "revenue_yoy": fin.get("revenue_yoy", round(random.uniform(-0.1, 0.3), 3)),
        "source": "demo",
    })


# ─────────────────────────────────────────────────────────────
# Symbol search
# ─────────────────────────────────────────────────────────────

_DEMO_SEARCH_INDEX = [
    {"symbol": "AAPL",  "name": "Apple Inc.",           "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "MSFT",  "name": "Microsoft Corp.",       "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "GOOGL", "name": "Alphabet Inc.",          "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "AMZN",  "name": "Amazon.com Inc.",        "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "NVDA",  "name": "NVIDIA Corp.",           "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "META",  "name": "Meta Platforms Inc.",   "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "TSLA",  "name": "Tesla Inc.",             "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "JPM",   "name": "JPMorgan Chase & Co.",  "exchange": "NYSE",   "type": "Equity"},
    {"symbol": "V",     "name": "Visa Inc.",              "exchange": "NYSE",   "type": "Equity"},
    {"symbol": "JNJ",   "name": "Johnson & Johnson",     "exchange": "NYSE",   "type": "Equity"},
    {"symbol": "WMT",   "name": "Walmart Inc.",           "exchange": "NYSE",   "type": "Equity"},
    {"symbol": "PG",    "name": "Procter & Gamble Co.",  "exchange": "NYSE",   "type": "Equity"},
    {"symbol": "MA",    "name": "Mastercard Inc.",        "exchange": "NYSE",   "type": "Equity"},
    {"symbol": "HD",    "name": "Home Depot Inc.",        "exchange": "NYSE",   "type": "Equity"},
    {"symbol": "DIS",   "name": "Walt Disney Co.",        "exchange": "NYSE",   "type": "Equity"},
    {"symbol": "NFLX",  "name": "Netflix Inc.",           "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "ADBE",  "name": "Adobe Inc.",             "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "PYPL",  "name": "PayPal Holdings Inc.",  "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "INTC",  "name": "Intel Corp.",            "exchange": "NASDAQ", "type": "Equity"},
    {"symbol": "AMD",   "name": "Advanced Micro Devices","exchange": "NASDAQ", "type": "Equity"},
]


def search_symbol(query: str, exchange: str = "US") -> str:
    """Search for stock symbols by company name.

    Tries Yahoo Finance first, falls back to demo search index.
    """
    q = query.lower()

    if _check_yfinance_connectivity():
        try:
            with _yf_lock:
                tickers = yf.Search(query, session=_http_session).get("quotes", [])
            results = [
                {"symbol": t.get("symbol", ""), "name": t.get("shortname", t.get("longname", "")),
                 "exchange": t.get("exchange", ""), "type": t.get("quoteType", ""),
                 "source": "yfinance"}
                for t in tickers[:10]
            ]
            return _to_json(results)
        except Exception:
            pass

    # Demo fallback: search by keyword in local index
    matches = [s for s in _DEMO_SEARCH_INDEX if q in s["name"].lower() or q in s["symbol"].lower()]
    for s in matches:
        s["source"] = "demo"
    return _to_json(matches[:10] or [{"error": f"No matches for '{query}' in demo index", "source": "demo"}])
