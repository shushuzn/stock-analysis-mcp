"""Technical indicator tools.

Calculates MACD, RSI, Bollinger Bands, KDJ, ATR, etc.
Uses yfinance data internally, falls back to demo data when offline.
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from typing import Any, Optional, Sequence

import pandas as pd
import yfinance as yf

from . import market  # for demo fallback


def _json_default(obj: Any) -> Any:
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    if hasattr(obj, "item"):
        return obj.item()
    if hasattr(obj, "tolist"):
        return obj.tolist()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _safe(val: Any) -> Optional[float]:
    try:
        v = float(val)
        return v if pd.notna(v) else None
    except Exception:
        return None


def _get_price_series(symbol: str, period: str = "6mo", interval: str = "1d") -> Optional[pd.DataFrame]:
    """Fetch price series from yfinance, falling back to demo data when offline."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval, auto_adjust=True)
        if not df.empty:
            return df
    except Exception:
        pass

    # Fall back to demo data from market.py
    raw = market.get_historical(symbol, period=period, interval=interval)
    try:
        parsed = json.loads(raw)
        records = parsed.get("data", [])
        if records:
            df = pd.DataFrame(records)
            df.set_index(pd.to_datetime(df["date"]), inplace=True)
            # Normalize column names to match yfinance (capitalized)
            rename = {c: c.capitalize() for c in df.columns if c != "date"}
            rename["volume"] = "Volume"
            df.rename(columns=rename, inplace=True)
            for col in ["Open", "High", "Low", "Close", "Volume"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            return df
    except Exception:
        pass
    return None


def calc_macd(
    symbol: str,
    period: str = "6mo",
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> str:
    """Calculate MACD (Moving Average Convergence Divergence).

    Args:
        symbol: Stock ticker
        period: Data period (1mo, 3mo, 6mo, 1y, etc.)
        fast: Fast EMA period (default 12)
        slow: Slow EMA period (default 26)
        signal: Signal line period (default 9)

    Returns:
        JSON with MACD line, signal line, histogram, and crossover dates.
    """
    try:
        df = _get_price_series(symbol, period)
        if df is None:
            return json.dumps({"error": "No data", "symbol": symbol})

        close = df["Close"]
        ema_fast = close.ewm(span=fast, adjust=False).mean()
        ema_slow = close.ewm(span=slow, adjust=False).mean()
        macd = ema_fast - ema_slow
        macd_signal = macd.ewm(span=signal, adjust=False).mean()
        macd_hist = macd - macd_signal

        # Find crossovers
        crossovers = []
        prev_macd = None
        prev_signal = None
        for i, (date, row) in enumerate(macd.items()):
            curr_signal = macd_signal.iloc[i]
            if prev_macd is not None and prev_signal is not None:
                if prev_macd < prev_signal and row > curr_signal:
                    crossovers.append({"date": str(date)[:10], "type": "golden_cross", "macd": _safe(row), "signal": _safe(curr_signal)})
                elif prev_macd > prev_signal and row < curr_signal:
                    crossovers.append({"date": str(date)[:10], "type": "death_cross", "macd": _safe(row), "signal": _safe(curr_signal)})
            prev_macd = row
            prev_signal = curr_signal

        # Recent values
        recent = min(30, len(macd))
        return json.dumps({
            "symbol": symbol.upper(),
            "params": {"fast": fast, "slow": slow, "signal": signal},
            "current": {
                "macd": _safe(macd.iloc[-1]),
                "signal": _safe(macd_signal.iloc[-1]),
                "histogram": _safe(macd_hist.iloc[-1]),
                "close": _safe(close.iloc[-1]),
            },
            "crossovers": crossovers[-10:],  # last 10 crossovers
            "count": len(crossovers),
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "symbol": symbol})


def calc_rsi(symbol: str, period: str = "6mo", window: int = 14) -> str:
    """Calculate RSI (Relative Strength Index).

    Args:
        symbol: Stock ticker
        period: Data period
        window: RSI window (default 14)

    Returns:
        JSON with RSI values and overbought/oversold signals.
    """
    try:
        df = _get_price_series(symbol, period)
        if df is None:
            return json.dumps({"error": "No data", "symbol": symbol})

        close = df["Close"]
        delta = close.diff()
        gain = delta.where(delta > 0, 0).rolling(window=window).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=window).mean()
        rs = gain / loss.replace(0, float("inf"))
        rsi = 100 - (100 / (1 + rs))

        current_rsi = rsi.iloc[-1]
        signal = "overbought" if current_rsi > 70 else "oversold" if current_rsi < 30 else "neutral"

        # Recent RSI values
        recent_rsi = [(str(rsi.index[i])[:10], round(_safe(rsi.iloc[i]) or 0, 2)) for i in range(-20, 0)]

        return json.dumps({
            "symbol": symbol.upper(),
            "window": window,
            "current": round(_safe(current_rsi) or 0, 2),
            "signal": signal,
            "recent": recent_rsi,
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "symbol": symbol})


def calc_bollinger(
    symbol: str,
    period: str = "6mo",
    window: int = 20,
    num_std: float = 2.0,
) -> str:
    """Calculate Bollinger Bands.

    Args:
        symbol: Stock ticker
        period: Data period
        window: Moving average window (default 20)
        num_std: Number of standard deviations (default 2.0)

    Returns:
        JSON with upper/lower bands, middle band, and position.
    """
    try:
        df = _get_price_series(symbol, period)
        if df is None:
            return json.dumps({"error": "No data", "symbol": symbol})

        close = df["Close"]
        mid = close.rolling(window=window).mean()
        std = close.rolling(window=window).std()
        upper = mid + (std * num_std)
        lower = mid - (std * num_std)

        current_close = close.iloc[-1]
        current_upper = upper.iloc[-1]
        current_lower = lower.iloc[-1]
        current_mid = mid.iloc[-1]

        # Position: 0 = at lower band, 100 = at upper band
        bandwidth = current_upper - current_lower
        position = ((current_close - current_lower) / bandwidth * 100) if bandwidth > 0 else 50

        signal = "overbought" if current_close > current_upper else "oversold" if current_close < current_lower else "within_bands"

        return json.dumps({
            "symbol": symbol.upper(),
            "params": {"window": window, "num_std": num_std},
            "current": {
                "close": round(_safe(current_close), 2),
                "upper": round(_safe(current_upper), 2),
                "middle": round(_safe(current_mid), 2),
                "lower": round(_safe(current_lower), 2),
                "bandwidth": round(_safe(bandwidth), 2),
                "position_pct": round(position, 1),
            },
            "signal": signal,
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "symbol": symbol})


def calc_kdj(
    symbol: str,
    period: str = "6mo",
    n: int = 9,
    m1: int = 3,
    m2: int = 3,
) -> str:
    """Calculate KDJ (Stochastic variant used in Chinese markets).

    Args:
        symbol: Stock ticker
        period: Data period
        n: RSV period (default 9)
        m1: K multiplier (default 3)
        m2: D multiplier (default 3)

    Returns:
        JSON with K, D, J values and golden/death cross signals.
    """
    try:
        df = _get_price_series(symbol, period)
        if df is None:
            return json.dumps({"error": "No data", "symbol": symbol})

        low_n = df["Low"].rolling(window=n).min()
        high_n = df["High"].rolling(window=n).max()
        rsv = (df["Close"] - low_n) / (high_n - low_n) * 100

        K = pd.Series(index=rsv.index, dtype=float)
        D = pd.Series(index=rsv.index, dtype=float)
        J = pd.Series(index=rsv.index, dtype=float)

        # Find first valid rsv index; if all NaN, return empty
        first_valid = rsv.first_valid_index()
        if first_valid is None:
            return json.dumps({
                "symbol": symbol.upper(),
                "params": {"n": n, "m1": m1, "m2": m2},
                "current": {"K": None, "D": None, "J": None},
                "crossovers": [],
                "note": "Insufficient data for KDJ calculation",
            }, default=_json_default, ensure_ascii=False)

        first_idx = rsv.index.get_loc(first_valid)
        K.iloc[first_idx] = 50.0
        D.iloc[first_idx] = 50.0
        for i in range(first_idx + 1, len(rsv)):
            rsv_val = rsv.iloc[i]
            k_val = K.iloc[i-1]
            if pd.isna(rsv_val):
                K.iloc[i] = k_val  # keep previous K when rsv is NaN
            else:
                K.iloc[i] = (2/3) * k_val + (1/3) * rsv_val
            d_val = D.iloc[i-1]
            k_i = K.iloc[i]
            if pd.isna(d_val) or pd.isna(k_i):
                D.iloc[i] = k_i
            else:
                D.iloc[i] = (2/3) * d_val + (1/3) * k_i

        J = 3 * K - 2 * D

        # Crossovers (skip rows where K or D is NaN)
        crossovers = []
        for i in range(1, len(K)):
            curr_k = K.iloc[i]
            curr_d = D.iloc[i]
            prev_k = K.iloc[i-1]
            prev_d = D.iloc[i-1]
            if pd.isna(curr_k) or pd.isna(curr_d) or pd.isna(prev_k) or pd.isna(prev_d):
                continue
            if prev_k < prev_d and curr_k > curr_d:
                crossovers.append({"date": str(K.index[i])[:10], "type": "golden_cross", "K": round(curr_k, 2), "D": round(curr_d, 2)})
            elif prev_k > prev_d and curr_k < curr_d:
                crossovers.append({"date": str(K.index[i])[:10], "type": "death_cross", "K": round(curr_k, 2), "D": round(curr_d, 2)})

        return json.dumps({
            "symbol": symbol.upper(),
            "params": {"n": n, "m1": m1, "m2": m2},
            "current": {
                "K": round(float(K.iloc[-1]), 2) if not pd.isna(K.iloc[-1]) else None,
                "D": round(float(D.iloc[-1]), 2) if not pd.isna(D.iloc[-1]) else None,
                "J": round(float(J.iloc[-1]), 2) if not pd.isna(J.iloc[-1]) else None,
            },
            "crossovers": crossovers[-10:],
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "symbol": symbol})


def calc_atr(symbol: str, period: str = "6mo", window: int = 14) -> str:
    """Calculate ATR (Average True Range) - volatility indicator.

    Args:
        symbol: Stock ticker
        period: Data period
        window: ATR period (default 14)

    Returns:
        JSON with current ATR and recent values.
    """
    try:
        df = _get_price_series(symbol, period)
        if df is None:
            return json.dumps({"error": "No data", "symbol": symbol})

        high = df["High"]
        low = df["Low"]
        close = df["Close"]

        tr1 = high - low
        tr2 = abs(high - close.shift(1))
        tr3 = abs(low - close.shift(1))
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = tr.rolling(window=window).mean()

        current = _safe(atr.iloc[-1])
        recent = [(str(atr.index[i])[:10], round(_safe(atr.iloc[i]) or 0, 4)) for i in range(-20, 0)]

        return json.dumps({
            "symbol": symbol.upper(),
            "window": window,
            "current": round(current or 0, 4),
            "recent": recent,
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "symbol": symbol})


def calc_all(symbol: str, period: str = "6mo") -> str:
    """Calculate all technical indicators at once.

    Args:
        symbol: Stock ticker
        period: Data period

    Returns:
        JSON with MACD, RSI, Bollinger Bands, KDJ, ATR summary.
    """
    try:
        macd_result = json.loads(calc_macd(symbol, period))
        rsi_result = json.loads(calc_rsi(symbol, period))
        bb_result = json.loads(calc_bollinger(symbol, period))
        kdj_result = json.loads(calc_kdj(symbol, period))
        atr_result = json.loads(calc_atr(symbol, period))

        return json.dumps({
            "symbol": symbol.upper(),
            "period": period,
            "macd": macd_result.get("current", {}),
            "rsi": {"value": rsi_result.get("current"), "signal": rsi_result.get("signal")},
            "bollinger": bb_result.get("current", {}),
            "kdj": kdj_result.get("current", {}),
            "atr": atr_result.get("current"),
        }, default=_json_default, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e), "symbol": symbol})
