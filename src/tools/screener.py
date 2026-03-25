"""Stock screener tools.

Screen stocks by fundamental and technical criteria.
"""

from __future__ import annotations

import json
from typing import Any, Optional

import pandas as pd
import yfinance as yf


def _safe(val: Any) -> Optional[float]:
    try:
        v = float(val)
        return v if pd.notna(v) else None
    except Exception:
        return None


def _json_default(obj: Any) -> Any:
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    if hasattr(obj, "item"):
        return obj.item()
    if hasattr(obj, "tolist"):
        return obj.tolist()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def screen_by_fundamentals(
    min_market_cap: float = 1e9,
    max_pe: float = 50.0,
    min_pe: float = 0.0,
    min_roe: float = 0.0,
    max_debt_equity: float = 200.0,
    min_dividend_yield: float = 0.0,
) -> str:
    """Screen stocks by fundamental criteria.

    Args:
        min_market_cap: Minimum market cap in USD (default 1B)
        max_pe: Maximum P/E ratio (default 50)
        min_pe: Minimum P/E ratio (default 0)
        min_roe: Minimum ROE (default 0, e.g. 0.15 for 15%)
        max_debt_equity: Maximum debt-to-equity ratio (default 200)
        min_dividend_yield: Minimum dividend yield (default 0, e.g. 0.02 for 2%)

    Returns:
        JSON with matching US stock symbols and their metrics.
        Note: yfinance free API limited; for full screening use paid data.
    """
    # Common large-cap US stocks for demo screening
    demo_tickers = [
        "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA", "BRK-B", "JPM", "JNJ",
        "V", "PG", "UNH", "HD", "MA", "DIS", "PYPL", "ADBE", "NFLX", "INTC",
        "CSCO", "PFE", "TMO", "ABT", "MRK", "PEP", "KO", "COST", "WMT", "AVGO",
        "NKE", "LLY", "TXN", "CMCSA", "QCOM", "DHR", "UPS", "PM", "NEE", "RTX",
    ]

    results = []
    for ticker_sym in demo_tickers:
        try:
            ticker = yf.Ticker(ticker_sym)
            info = ticker.fast_info or {}
            detailed_info = ticker.info or {}

            mc = info.get("marketCap", 0) or detailed_info.get("marketCap", 0)
            pe = info.get("trailingPE", 0) or detailed_info.get("trailingPE", 0)
            roe = detailed_info.get("returnOnEquity", 0) or 0
            de = detailed_info.get("debtToEquity", 0) or 0
            div = detailed_info.get("dividendYield", 0) or 0

            if mc and mc >= min_market_cap:
                if pe and min_pe <= pe <= max_pe:
                    if roe and roe >= min_roe:
                        if de and 0 <= de <= max_debt_equity:
                            if div >= min_dividend_yield:
                                results.append({
                                    "symbol": ticker_sym,
                                    "name": info.get("shortName", ""),
                                    "market_cap_b": round(mc / 1e9, 1),
                                    "pe": round(_safe(pe) or 0, 2),
                                    "roe": f"{round(_safe(roe) * 100, 1) if roe else 0}%",
                                    "debt_equity": round(_safe(de) or 0, 1),
                                    "dividend_yield": f"{round(_safe(div) * 100, 2) if div else 0}%",
                                    "price": round(_safe(info.get("lastPrice", 0)) or 0, 2),
                                })
        except Exception:
            continue

    results.sort(key=lambda x: x["market_cap_b"], reverse=True)

    return json.dumps({
        "criteria": {
            "min_market_cap_b": round(min_market_cap / 1e9, 1),
            "pe_range": [min_pe, max_pe],
            "min_roe": f"{min_roe * 100}%",
            "max_debt_equity": max_debt_equity,
            "min_dividend_yield": f"{min_dividend_yield * 100}%",
        },
        "count": len(results),
        "matches": results,
    }, default=_json_default, ensure_ascii=False)


def screen_technical(
    min_price: float = 10.0,
    max_price: float = 500.0,
    min_volume: int = 1_000_000,
    trend: str = "any",
    period: str = "3mo",
) -> str:
    """Screen stocks by technical criteria.

    Args:
        min_price: Minimum stock price (default 10)
        max_price: Maximum stock price (default 500)
        min_volume: Minimum average volume (default 1M)
        trend: "bullish", "bearish", or "any" (default "any")
        period: Analysis period

    Returns:
        JSON with matching symbols and trend signals.
    """
    demo_tickers = [
        "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA", "JPM", "JNJ",
        "V", "PG", "UNH", "HD", "MA", "ADBE", "NFLX", "INTC", "PFE", "NKE",
        "LLY", "QCOM", "DHR", "UPS", "NEE", "AVGO", "TXN", "CMCSA", "KO", "PEP",
    ]

    results = []
    for ticker_sym in demo_tickers:
        try:
            ticker = yf.Ticker(ticker_sym)
            info = ticker.fast_info or {}
            last_price = info.get("lastPrice", 0)
            volume = info.get("lastVolume", 0)

            if not last_price or not (min_price <= last_price <= max_price):
                continue
            if volume and volume < min_volume:
                continue

            # Simple trend: compare 20-day MA vs 50-day MA
            df = ticker.history(period=period, auto_adjust=True)
            if len(df) < 60:
                continue

            ma20 = df["Close"].rolling(20).mean().iloc[-1]
            ma50 = df["Close"].rolling(50).mean().iloc[-1]
            current = df["Close"].iloc[-1]

            if ma20 > ma50:
                trend_signal = "bullish"
            elif ma20 < ma50:
                trend_signal = "bearish"
            else:
                trend_signal = "neutral"

            if trend != "any" and trend_signal != trend:
                continue

            # RSI
            delta = df["Close"].diff()
            gain = delta.where(delta > 0, 0).rolling(14).mean().iloc[-1]
            loss = (-delta.where(delta < 0, 0)).rolling(14).mean().iloc[-1]
            rs = gain / loss if loss != 0 else 100
            rsi = 100 - (100 / (1 + rs))

            results.append({
                "symbol": ticker_sym,
                "price": round(last_price, 2),
                "volume": int(volume) if volume else 0,
                "trend": trend_signal,
                "rsi": round(_safe(rsi) or 50, 1),
                "ma20": round(_safe(ma20), 2),
                "ma50": round(_safe(ma50), 2),
                "price_vs_ma20": f"{round((last_price / ma20 - 1) * 100, 1)}%",
                "price_vs_ma50": f"{round((last_price / ma50 - 1) * 100, 1)}%",
            })
        except Exception:
            continue

    results.sort(key=lambda x: x["rsi"], reverse=(trend == "bearish"))
    return json.dumps({
        "criteria": {
            "price_range": [min_price, max_price],
            "min_volume": f"{min_volume / 1e6:.0f}M",
            "trend": trend,
            "period": period,
        },
        "count": len(results),
        "matches": results,
    }, default=_json_default, ensure_ascii=False)
