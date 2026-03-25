"""Comprehensive analysis tools.

Multi-stock comparison, trend analysis, report generation.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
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


def compare_stocks(symbols: list[str], period: str = "1y") -> str:
    """Compare multiple stocks by price performance and fundamentals.

    Args:
        symbols: List of stock tickers (e.g. ["AAPL", "MSFT", "GOOGL"])
        period: Comparison period

    Returns:
        JSON with performance metrics and comparison table.
    """
    try:
        results = []
        for sym in symbols:
            try:
                ticker = yf.Ticker(sym)
                info = ticker.fast_info or ticker.info or {}
                df = ticker.history(period=period, auto_adjust=True)

                if df.empty:
                    continue

                start_price = df["Close"].iloc[0]
                end_price = df["Close"].iloc[-1]
                start_date = str(df.index[0])[:10]
                end_date = str(df.index[-1])[:10]
                pct_change = (end_price / start_price - 1) * 100

                # Volatility (annualized)
                daily_returns = df["Close"].pct_change().dropna()
                volatility = daily_returns.std() * (252 ** 0.5) * 100

                # Max drawdown
                rolling_max = df["Close"].cummax()
                drawdown = (df["Close"] - rolling_max) / rolling_max * 100
                max_drawdown = drawdown.min()

                # Sharpe-like ratio (simplified, assuming 0% risk-free rate)
                sharpe = pct_change / volatility if volatility > 0 else 0

                results.append({
                    "symbol": sym.upper(),
                    "period": period,
                    "start_price": round(_safe(start_price) or 0, 2),
                    "end_price": round(_safe(end_price) or 0, 2),
                    "change_pct": round(pct_change, 2),
                    "start_date": start_date,
                    "end_date": end_date,
                    "volatility_ann": round(volatility, 2),
                    "max_drawdown": round(max_drawdown, 2),
                    "sharpe_ratio": round(sharpe, 2),
                    "market_cap_b": round((info.get("marketCap", 0) or 0) / 1e9, 1),
                    "pe_ratio": round(_safe(info.get("trailingPE", 0)) or 0, 2),
                })
            except Exception:
                continue

        # Sort by change_pct descending
        results.sort(key=lambda x: x["change_pct"], reverse=True)

        return json.dumps({
            "period": period,
            "count": len(results),
            "comparison": results,
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e)})


def analyze_trend(
    symbol: str,
    period: str = "1y",
    short_ma: int = 20,
    long_ma: int = 60,
) -> str:
    """Analyze price trend with moving average crossovers.

    Args:
        symbol: Stock ticker
        period: Analysis period
        short_ma: Short MA period (default 20)
        long_ma: Long MA period (default 60)

    Returns:
        JSON with trend analysis, signals, and statistics.
    """
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, auto_adjust=True)

        if df.empty:
            return json.dumps({"error": "No data", "symbol": symbol})

        close = df["Close"]
        ma_short = close.rolling(short_ma).mean()
        ma_long = close.rolling(long_ma).mean()

        # Trend direction
        current_ma_short = ma_short.iloc[-1]
        current_ma_long = ma_long.iloc[-1]
        current_price = close.iloc[-1]

        if current_ma_short > current_ma_long:
            trend = "uptrend"
        elif current_ma_short < current_ma_long:
            trend = "downtrend"
        else:
            trend = "sideways"

        # Price position relative to MAs
        price_vs_short = (current_price / current_ma_short - 1) * 100 if current_ma_short else 0
        price_vs_long = (current_price / current_ma_long - 1) * 100 if current_ma_long else 0

        # Count crossover events
        crossovers = []
        prev_short = None
        prev_long = None
        for i in range(long_ma, len(ma_short)):
            s = ma_short.iloc[i]
            l = ma_long.iloc[i]
            if prev_short is not None and prev_long is not None:
                if prev_short <= prev_long and s > l:
                    crossovers.append({"date": str(df.index[i])[:10], "type": "bullish_cross", "short_ma": round(_safe(s), 2), "long_ma": round(_safe(l), 2)})
                elif prev_short >= prev_long and s < l:
                    crossovers.append({"date": str(df.index[i])[:10], "type": "bearish_cross", "short_ma": round(_safe(s), 2), "long_ma": round(_safe(l), 2)})
            prev_short = s
            prev_long = l

        # Strength of trend
        above_short = current_price > current_ma_short
        above_long = current_price > current_ma_long
        strength_score = (above_short + above_long) * 50  # 0, 50, or 100

        # Recent performance
        ret_1m = (current_price / close.iloc[-22] - 1) * 100 if len(close) > 22 else 0
        ret_3m = (current_price / close.iloc[-66] - 1) * 100 if len(close) > 66 else 0
        ret_6m = (current_price / close.iloc[-126] - 1) * 100 if len(close) > 126 else 0

        return json.dumps({
            "symbol": symbol.upper(),
            "period": period,
            "trend": trend,
            "strength_score": round(strength_score, 0),
            "current": {
                "price": round(_safe(current_price), 2),
                "ma_short": round(_safe(current_ma_short), 2),
                "ma_long": round(_safe(current_ma_long), 2),
            },
            "position": {
                "vs_short_ma": f"{'+' if price_vs_short > 0 else ''}{round(price_vs_short, 2)}%",
                "vs_long_ma": f"{'+' if price_vs_long > 0 else ''}{round(price_vs_long, 2)}%",
            },
            "returns": {
                "1m": f"{'+' if ret_1m > 0 else ''}{round(ret_1m, 2)}%",
                "3m": f"{'+' if ret_3m > 0 else ''}{round(ret_3m, 2)}%",
                "6m": f"{'+' if ret_6m > 0 else ''}{round(ret_6m, 2)}%",
            },
            "crossovers_count": len(crossovers),
            "recent_crossovers": crossovers[-10:],
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "symbol": symbol})


def get_summary(symbol: str, period: str = "3mo") -> str:
    """Get a comprehensive single-stock summary report.

    Args:
        symbol: Stock ticker
        period: Analysis period

    Returns:
        JSON with full analysis summary.
    """
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.fast_info or ticker.info or {}
        df = ticker.history(period=period, auto_adjust=True)

        if df.empty:
            return json.dumps({"error": "No data", "symbol": symbol})

        close = df["Close"]
        volume = df["Volume"]
        current_price = close.iloc[-1]

        # Price stats
        pct_change = (close.iloc[-1] / close.iloc[0] - 1) * 100
        high_period = close.max()
        low_period = close.min()
        avg_volume = volume.mean()

        # Simple trend (MA)
        ma20 = close.rolling(20).mean().iloc[-1]
        ma60 = close.rolling(60).mean().iloc[-1] if len(close) >= 60 else ma20

        if ma20 > ma60:
            trend = "uptrend"
        elif ma20 < ma60:
            trend = "downtrend"
        else:
            trend = "sideways"

        # RSI
        delta = close.diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean().iloc[-1]
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean().iloc[-1]
        rs = gain / loss if loss != 0 else 50
        rsi = 100 - (100 / (1 + rs))

        # Bollinger position
        bb20 = close.rolling(20)
        bb_mid = bb20.mean().iloc[-1]
        bb_std = bb20.std().iloc[-1]
        bb_upper = bb_mid + 2 * bb_std
        bb_lower = bb_mid - 2 * bb_std
        bb_pos = (current_price - bb_lower) / (bb_upper - bb_lower) * 100 if bb_upper != bb_lower else 50

        # MACD
        ema12 = close.ewm(span=12).mean().iloc[-1]
        ema26 = close.ewm(span=26).mean().iloc[-1]
        macd = ema12 - ema26
        signal = close.ewm(span=9).mean().iloc[-1]
        macd_hist = macd - signal

        fundamentals = {
            "market_cap_b": round((info.get("marketCap", 0) or 0) / 1e9, 1),
            "pe_ratio": round(_safe(info.get("trailingPE", 0)) or 0, 2),
            "forward_pe": round(_safe(info.get("forwardPE", 0)) or 0, 2),
            "dividend_yield": f"{round((info.get('dividendYield', 0) or 0) * 100, 2)}%",
            "eps": round(_safe(info.get("trailingEps", 0)) or 0, 2),
            "beta": round(_safe(info.get("beta", 0)) or 0, 2),
            "recommendation": info.get("recommendationKey", "N/A"),
        }

        return json.dumps({
            "symbol": symbol.upper(),
            "period": period,
            "timestamp": datetime.now().isoformat(),
            "price": {
                "current": round(_safe(current_price), 2),
                "change_pct": f"{'+' if pct_change > 0 else ''}{round(pct_change, 2)}%",
                "high": round(_safe(high_period), 2),
                "low": round(_safe(low_period), 2),
                "avg_volume_m": round(avg_volume / 1e6, 1),
            },
            "trend": {
                "direction": trend,
                "ma20": round(_safe(ma20), 2),
                "ma60": round(_safe(ma60), 2),
                "rsi": round(_safe(rsi), 1),
                "rsi_signal": "overbought" if rsi > 70 else "oversold" if rsi < 30 else "neutral",
            },
            "technical": {
                "macd": round(_safe(macd), 3),
                "signal": round(_safe(signal), 3),
                "macd_hist": round(_safe(macd_hist), 3),
                "bollinger_pos": round(bb_pos, 1),
                "bollinger_upper": round(_safe(bb_upper), 2),
                "bollinger_lower": round(_safe(bb_lower), 2),
            },
            "fundamentals": fundamentals,
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "symbol": symbol})
