"""China A-shares market data via Tencent Finance API.

Primary source: Tencent qt.gtimg.cn (works through most proxies)
Fallback: akshare (eastmoney, requires direct internet)
Demo: realistic sample data when all sources unavailable

Data source domains reachable through HTTP proxy:
- qt.gtimg.cn (Tencent Finance) — ✅ works through proxy
- hq.sinajs.cn (Sina Finance) — ✅ works through proxy (with headers)
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from typing import Any, Optional

import pandas as pd
import requests

try:
    import akshare as ak
    AKSHARE_AVAILABLE = True
except ImportError:
    AKSHARE_AVAILABLE = False


# ─────────────────────────────────────────────────────────────
# HTTP session (shared, with proper headers for Chinese APIs)
# ─────────────────────────────────────────────────────────────

_session = requests.Session()
_session.headers.update({
    "Referer": "https://finance.qq.com",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
})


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


# ─────────────────────────────────────────────────────────────
# Demo data (last resort)
# ─────────────────────────────────────────────────────────────

_DEMO_A_SHARES = {
    "600519": {"name": "贵州茅台",  "price": 1408.58, "change_pct": 0.09,  "volume": 15474,  "market_cap": 17639e8, "pe": 27.5, "pb": 11.2},
    "000001": {"name": "平安银行",  "price": 12.45,   "change_pct": -0.32, "volume": 3215600, "market_cap": 2345e8,  "pe": 5.8,  "pb": 0.65},
    "000002": {"name": "万科A",     "price": 8.21,   "change_pct": -1.20, "volume": 5432000, "market_cap": 987e8,   "pe": 8.2,  "pb": 0.72},
    "600036": {"name": "招商银行",  "price": 38.92,  "change_pct": 0.55,  "volume": 1234000, "market_cap": 9876e8,  "pe": 7.8,  "pb": 1.15},
    "601318": {"name": "中国平安",  "price": 45.67,  "change_pct": -0.18, "volume": 987000,  "market_cap": 8345e8,  "pe": 9.2,  "pb": 1.08},
    "600276": {"name": "恒瑞医药",  "price": 52.30,  "change_pct": 1.45,  "volume": 765000,  "market_cap": 3456e8,  "pe": 65.3, "pb": 8.5},
    "000858": {"name": "五粮液",    "price": 142.50, "change_pct": 0.82,  "volume": 654000,  "market_cap": 5678e8,  "pe": 18.5, "pb": 4.2},
    "600887": {"name": "伊利股份",  "price": 28.40,  "change_pct": -0.56, "volume": 876000,  "market_cap": 1876e8,  "pe": 21.3, "pb": 3.8},
    "601888": {"name": "中国中免",  "price": 68.90,  "change_pct": 2.15,  "volume": 543000,  "market_cap": 1456e8,  "pe": 32.1, "pb": 5.6},
    "002475": {"name": "立讯精密",  "price": 31.20,  "change_pct": -0.88, "volume": 2341000, "market_cap": 2134e8,  "pe": 28.7, "pb": 4.9},
}


def _demo_quote(symbol: str) -> dict:
    upper = symbol.upper().rjust(6, "0")
    d = _DEMO_A_SHARES.get(upper, {
        "name": f"{symbol}", "price": round(random.uniform(5, 200), 2),
        "change_pct": round(random.uniform(-5, 5), 2),
        "volume": int(random.uniform(1e5, 1e7)),
        "market_cap": int(random.uniform(100e8, 10000e8)),
        "pe": round(random.uniform(5, 60), 1),
        "pb": round(random.uniform(0.5, 15), 2),
    })
    jitter = random.uniform(-0.3, 0.3)
    price = round(d["price"] * (1 + jitter / 100), 2)
    return {
        "symbol": upper,
        "name": d["name"],
        "price": price,
        "change_pct": round(d["change_pct"] + jitter, 2),
        "change_abs": round(price * d["change_pct"] / 100, 2),
        "volume": int(d["volume"] * random.uniform(0.8, 1.2)),
        "turnover": int(d["volume"] * price * 100),
        "open": round(price * random.uniform(0.98, 1.02), 2),
        "high": round(price * random.uniform(1.0, 1.05), 2),
        "low": round(price * random.uniform(0.95, 1.0), 2),
        "close_prev": round(price / (1 + d["change_pct"] / 100), 2),
        "pe": d.get("pe"),
        "pb": d.get("pb"),
        "market_cap": d.get("market_cap"),
        "source": "demo",
        "timestamp": datetime.now().isoformat(),
    }


# ─────────────────────────────────────────────────────────────
# Tencent Finance API (primary — works through proxy)
# ─────────────────────────────────────────────────────────────

def _fetch_tencent_quote(symbol: str) -> Optional[dict]:
    """Fetch A-share quote via Tencent qt.gtimg.cn API.

    URL: https://qt.gtimg.cn/q=sh600519 (sh=SSE, sz=SZSE)
    Response: v_sh600519="1~贵州茅台~600519~1408.58~1407.33~..."
    Fields separated by tilde (~).
    """
    sym = symbol.strip().upper().rjust(6, "0")
    # Determine exchange prefix
    if sym.startswith("6") or sym.startswith("601") or sym.startswith("688"):
        prefix = "sh"
    else:
        prefix = "sz"

    try:
        url = f"https://qt.gtimg.cn/q={prefix}{sym}"
        resp = _session.get(url, timeout=8)
        resp.encoding = "gbk"
        text = resp.text
        if "v_" not in text or "=" not in text:
            return None

        raw = text.split('="')[1].rstrip('";\n')
        parts = raw.split("~")
        if len(parts) < 40:
            return None

        price = _safe(parts[3])
        prev_close = _safe(parts[4])
        open_p = _safe(parts[5])
        vol = _safe(parts[6])       # volume in lots (手)
        amount = _safe(parts[9])    # turnover amount
        high = _safe(parts[33])
        low = _safe(parts[34])
        pe = _safe(parts[39])
        pb = _safe(parts[46])
        market_cap = _safe(parts[44])  # total market cap (万元)
        name = parts[1]

        change_pct = None
        change_abs = None
        if price and prev_close:
            change_abs = round(price - prev_close, 2)
            change_pct = round((price - prev_close) / prev_close * 100, 2)

        return {
            "symbol": sym,
            "name": name,
            "price": price,
            "change_pct": change_pct,
            "change_abs": change_abs,
            "volume": int(vol * 100) if vol else None,  # 手 → shares
            "turnover": amount,
            "open": open_p,
            "high": high,
            "low": low,
            "close_prev": prev_close,
            "pe": pe,
            "pb": pb,
            "market_cap": int(market_cap * 10000) if market_cap else None,  # 万 → 元
            "source": "tencent",
            "timestamp": datetime.now().isoformat(),
        }
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────
# Tencent historical K-line API (primary — works through proxy)
# ─────────────────────────────────────────────────────────────

def _period_to_tencent(period: str) -> str:
    """Map period name to Tencent API period string."""
    mapping = {"daily": "day", "weekly": "week", "monthly": "month"}
    return mapping.get(period.lower(), "day")


def _fetch_china_historical(
    symbol: str,
    period: str = "daily",
    start: str = "",
    end: str = "",
    adjust: str = "qfq",
) -> Optional[list[dict]]:
    """Fetch historical OHLCV for China A-share via Tencent ifzq API.

    API: https://web.ifzq.gtimg.cn/appstock/app/fqkline/get
    Response: kline_dayqfq={"code":0,"data":{"sh600519":{"qfqday":[[date,open,close,high,low,vol],...]}}}
    Period: day, week, month
    Adjust: qfq (forward-adjusted), hfq (no adjustment)
    """
    sym = symbol.strip().upper().rjust(6, "0")
    # Exchange prefix
    if sym.startswith("6") or sym.startswith("601") or sym.startswith("688"):
        prefix = "sh"
    else:
        prefix = "sz"

    period_str = _period_to_tencent(period)
    qfq = "hfq" if adjust == "hfq" else "qfq"
    start_date = start or "2024-01-01"
    end_date = end or datetime.now().strftime("%Y-%m-%d")

    try:
        url = (
            f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
            f"?_var=kline_{period_str}{qfq}"
            f"&param={prefix}{sym},{period_str},{start_date},{end_date},300,{qfq}"
            f"&r=0.1"
        )
        resp = _session.get(url, timeout=10)
        raw = resp.text
        if "=" in raw:
            raw = raw[raw.index("=") + 1:]
        data = json.loads(raw)

        # Keys: "qfqday", "hfqday", "qfqweek", "hfqweek", "qfqmonth", "hfqmonth"
        suffix = f"{qfq}{period_str}"  # e.g. "qfqday", "hfqweek"
        records_raw = data.get("data", {}).get(f"{prefix}{sym}", {}).get(suffix, [])

        if not records_raw:
            return None

        records = []
        for r in records_raw:
            if len(r) < 6:
                continue
            records.append({
                "date": r[0],
                "open":   _safe(r[1]),
                "close":  _safe(r[2]),
                "high":   _safe(r[3]),
                "low":    _safe(r[4]),
                "volume": int(float(r[5]) * 100) if r[5] else 0,  # lots → shares
            })
        return records
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────
# Tools
# ─────────────────────────────────────────────────────────────


def get_a_share_quote(symbol: str) -> str:
    """Get real-time quote for China A-share stock.

    Tries: Tencent Finance API → akshare → demo data
    """
    # Try Tencent first (works through proxy)
    data = _fetch_tencent_quote(symbol)
    if data:
        return json.dumps(data, ensure_ascii=False)

    # Fall back to akshare (may fail due to GFW)
    if AKSHARE_AVAILABLE:
        try:
            sym = symbol.strip().upper()
            if not any(sym.endswith(s) for s in [".SZ", ".SS", ".SH"]):
                if sym.startswith("6") or sym.startswith("601") or sym.startswith("688"):
                    sym = sym + ".SS"
                else:
                    sym = sym + ".SZ"

            df = ak.stock_zh_a_spot_em()
            row = df[df["代码"] == symbol.strip().rjust(6, "0")]
            if not row.empty:
                r = row.iloc[0]
                return json.dumps({
                    "symbol": symbol.upper(),
                    "market": "A-share",
                    "name": str(r.get("名称", "")),
                    "price": _safe(r.get("最新价")),
                    "change_pct": _safe(r.get("涨跌幅")),
                    "change_abs": _safe(r.get("涨跌额")),
                    "volume": _safe(r.get("成交量")),
                    "turnover": _safe(r.get("成交额")),
                    "amplitude": _safe(r.get("振幅")),
                    "high": _safe(r.get("最高")),
                    "low": _safe(r.get("最低")),
                    "open": _safe(r.get("今开")),
                    "close_prev": _safe(r.get("昨收")),
                    "pe": _safe(r.get("市盈率-动态")),
                    "pb": _safe(r.get("市净率")),
                    "market_cap": _safe(r.get("总市值")),
                    "source": "akshare",
                    "timestamp": datetime.now().isoformat(),
                }, ensure_ascii=False)
        except Exception:
            pass

    # Demo fallback
    return json.dumps(_demo_quote(symbol), ensure_ascii=False)


def get_a_share_historical(
    symbol: str,
    period: str = "daily",
    start: str = "",
    end: str = "",
    adjust: str = "qfq",
) -> str:
    """Get historical OHLCV for China A-share.

    Tries: Tencent Finance API (ifzq) → akshare → demo data
    Tencent provides day/week/month K-line with forward-adjustment via web.ifzq.gtimg.cn
    """
    # Try Tencent historical API first (works through proxy)
    records = _fetch_china_historical(symbol, period, start, end, adjust)
    if records:
        return json.dumps({
            "symbol": symbol.upper(),
            "market": "A-share",
            "period": period,
            "adjust": adjust,
            "count": len(records),
            "data": records[-100:],
            "source": "tencent",
        }, ensure_ascii=False)

    # Fall back to akshare
    if AKSHARE_AVAILABLE:
        try:
            df = ak.stock_zh_a_hist(
                symbol=symbol,
                period=period,
                start_date=start or "20230101",
                end_date=end or datetime.now().strftime("%Y%m%d"),
                adjust=adjust,
            )
            if not df.empty:
                records = []
                for _, row in df.iterrows():
                    records.append({
                        "date": str(row.get("日期", ""))[:10],
                        "open": _safe(row.get("开盘")),
                        "high": _safe(row.get("最高")),
                        "low": _safe(row.get("最低")),
                        "close": _safe(row.get("收盘")),
                        "volume": _safe(row.get("成交量")),
                        "turnover": _safe(row.get("成交额")),
                        "amp": _safe(row.get("振幅")),
                        "change_pct": _safe(row.get("涨跌幅")),
                        "change_abs": _safe(row.get("涨跌额")),
                        "turnover_rate": _safe(row.get("换手率")),
                    })
                return json.dumps({
                    "symbol": symbol.upper(),
                    "market": "A-share",
                    "period": period,
                    "adjust": adjust,
                    "count": len(records),
                    "data": records[-100:],
                    "source": "akshare",
                }, ensure_ascii=False)
        except Exception:
            pass

    # Demo fallback
    return json.dumps({
        "symbol": symbol.upper(),
        "market": "A-share",
        "period": period,
        "adjust": adjust,
        "count": 0,
        "data": [],
        "source": "demo",
        "error": "All A-share historical sources failed.",
    }, ensure_ascii=False)


def get_a_share_fundamentals(symbol: str) -> str:
    """Get fundamental data for China A-share.

    Tries: akshare → demo data
    """
    if AKSHARE_AVAILABLE:
        try:
            df = ak.stock_individual_info_em(symbol=symbol)
            info = {row["item"]: row["value"] for _, row in df.iterrows()}

            try:
                financials = ak.stock_financial_analysis_indicator(symbol=symbol, start_year="2023")
                latest = financials.iloc[-1] if not financials.empty else {}
            except Exception:
                latest = {}

            result = {
                "symbol": symbol,
                "market": "A-share",
                "name": info.get("股票名称", ""),
                "industry": info.get("行业", ""),
                "listing_date": info.get("上市时间", ""),
                "total_shares": info.get("总股本", ""),
                "float_shares": info.get("流通股本", ""),
                "market_cap": info.get("总市值", ""),
                "float_cap": info.get("流通市值", ""),
                "pe_dynamic": _safe(latest.get("市盈率(动态)")) if latest else None,
                "pe_static": _safe(latest.get("市盈率(静)")) if latest else None,
                "pb_ratio": _safe(latest.get("市净率")) if latest else None,
                "roe": _safe(latest.get("净资产收益率")) if latest else None,
                "gross_margin": _safe(latest.get("毛利率")) if latest else None,
                "net_margin": _safe(latest.get("净利率")) if latest else None,
                "debt_ratio": _safe(latest.get("资产负债率")) if latest else None,
                "revenue_yoy": _safe(latest.get("营业收入同比")) if latest else None,
                "profit_yoy": _safe(latest.get("净利润同比")) if latest else None,
                "source": "akshare",
            }
            return json.dumps(result, ensure_ascii=False, default=_json_default)
        except Exception:
            pass

    # Demo fallback
    sym = symbol.strip().upper().rjust(6, "0")
    demo = _DEMO_A_SHARES.get(sym, {})
    return json.dumps({
        "symbol": sym,
        "market": "A-share",
        "name": demo.get("name", f"{sym}"),
        "pe": demo.get("pe"),
        "pb": demo.get("pb"),
        "market_cap": demo.get("market_cap"),
        "source": "demo",
        "note": "Fundamentals via akshare failed; returning demo data",
    }, ensure_ascii=False, default=_json_default)


def screen_a_shares(
    min_market_cap: float = 50e9,
    max_pe: float = 50.0,
    min_roe: float = 0.0,
    trade_date: str = "",
) -> str:
    """Screen China A-shares by fundamentals.

    Note: akshare required for screening; falls back to demo top stocks.
    """
    if AKSHARE_AVAILABLE:
        try:
            df = ak.stock_a_indicator_lg(symbol="3", indicator="3")
            if df is None or df.empty:
                raise ValueError("Empty screener result")

            results = []
            for _, row in df.iterrows():
                try:
                    mc_str = str(row.get("总市值", "0"))
                    mc = float(mc_str.replace("亿", "").replace("万", "").replace("元", "")) * 1e8
                    pe = _safe(row.get("市盈率-动态", 0))
                    roe = _safe(row.get("净资产收益率", 0))

                    if pe and pe > max_pe:
                        continue
                    if roe is not None and roe < min_roe:
                        continue
                    if mc < min_market_cap:
                        continue

                    results.append({
                        "symbol": str(row.get("代码", "")),
                        "name": str(row.get("名称", "")),
                        "price": _safe(row.get("最新价")),
                        "pe": round(pe, 2) if pe else None,
                        "roe": round(roe, 2) if roe else None,
                        "market_cap_yi": round(mc / 1e8, 0),
                        "revenue_yoy": _safe(row.get("营收同比")),
                        "profit_yoy": _safe(row.get("净利润同比")),
                    })
                except Exception:
                    continue

            return json.dumps({
                "criteria": {"min_market_cap_yi": min_market_cap / 1e9, "max_pe": max_pe, "min_roe": min_roe},
                "count": len(results),
                "source": "akshare",
                "matches": results[:50],
            }, ensure_ascii=False, default=_json_default)
        except Exception:
            pass

    # Demo fallback: filter demo stocks by criteria
    matches = []
    for sym, d in _DEMO_A_SHARES.items():
        pe = d.get("pe", 999)
        mc = d.get("market_cap", 0)
        if pe and pe <= max_pe and mc >= min_market_cap:
            matches.append({
                "symbol": sym,
                "name": d["name"],
                "price": d["price"],
                "pe": pe,
                "pb": d.get("pb"),
                "market_cap_yi": round(mc / 1e8, 0),
            })
    matches.sort(key=lambda x: x["pe"] if x["pe"] else 999)
    return json.dumps({
        "criteria": {"min_market_cap_yi": min_market_cap / 1e9, "max_pe": max_pe, "min_roe": min_roe},
        "count": len(matches),
        "source": "demo",
        "matches": matches[:50],
        "note": "akshare unavailable; returning demo-filtered results",
    }, ensure_ascii=False)


def get_index_components(code: str = "000300") -> str:
    """Get constituent stocks of a China index.

    Note: Requires akshare for full constituent list.
    """
    if AKSHARE_AVAILABLE:
        try:
            if code == "000300":
                cons = ak.index_zh_a_weight(symbol="000300", date=datetime.now().strftime("%Y%m%d"))
                results = [{"symbol": r["代码"], "name": r["名称"], "weight": r["权重"]} for _, r in cons.iterrows()]
            else:
                df = ak.stock_zh_index_spot_em()
                row = df[df["指数代码"] == code]
                if row.empty:
                    return json.dumps({"error": f"Index {code} not found"})
                results = [{"symbol": str(row.iloc[0]["指数代码"]), "name": str(row.iloc[0]["指数名称"])}]

            return json.dumps({
                "index": code,
                "count": len(results),
                "source": "akshare",
                "constituents": results[:100],
            }, ensure_ascii=False)
        except Exception:
            pass

    # Demo: return partial CSI 300 constituents
    demo_index = {
        "000300": [
            {"symbol": "600519", "name": "贵州茅台",  "weight": 5.12},
            {"symbol": "600036", "name": "招商银行",  "weight": 3.45},
            {"symbol": "601318", "name": "中国平安",  "weight": 2.87},
            {"symbol": "600276", "name": "恒瑞医药",  "weight": 2.34},
            {"symbol": "000858", "name": "五粮液",    "weight": 2.01},
            {"symbol": "601888", "name": "中国中免",  "weight": 1.87},
            {"symbol": "600887", "name": "伊利股份",  "weight": 1.65},
        ],
        "000001": [
            {"symbol": "600519", "name": "贵州茅台",  "weight": 10.2},
            {"symbol": "600036", "name": "招商银行",  "weight": 8.5},
            {"symbol": "601318", "name": "中国平安",  "weight": 7.2},
        ],
    }
    return json.dumps({
        "index": code,
        "count": len(demo_index.get(code, [])),
        "source": "demo",
        "constituents": demo_index.get(code, []),
        "note": "akshare unavailable; returning partial demo data",
    }, ensure_ascii=False)
