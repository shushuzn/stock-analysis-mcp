"""Stock Analysis MCP Server.

Provides market data, technical analysis, screening, and
comprehensive stock analysis via the Model Context Protocol.

Works with OpenClaw, Claude Desktop, and any MCP-compatible client.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any, Callable, Optional

# MCP protocol types (minimal implementation)
from .tools import market, technical, screener, analyzer, china

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("stock-mcp")


# ─────────────────────────────────────────────────────────────
# MCP Protocol (JSON-RPC 2.0)
# ─────────────────────────────────────────────────────────────


class MCPResponse:
    """Encapsulates an MCP JSON-RPC response or notification."""

    def __init__(
        self,
        jsonrpc: str = "2.0",
        id: Optional[int | str] = None,
        result: Any = None,
        error: Optional[dict] = None,
    ):
        self.jsonrpc = jsonrpc
        self.id = id
        self.result = result
        self.error = error

    def to_dict(self) -> dict:
        d = {"jsonrpc": self.jsonrpc}
        if self.id is not None:
            d["id"] = self.id
        if self.error is not None:
            d["error"] = self.error
        elif self.result is not None:
            d["result"] = self.result
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


# ─────────────────────────────────────────────────────────────
# Tool Registry
# ─────────────────────────────────────────────────────────────


TOOL_FUNCTIONS: dict[str, Callable[..., str]] = {
    # Market data
    "get_quote": market.get_quote,
    "get_quotes": market.get_quotes,
    "get_historical": market.get_historical,
    "get_fundamentals": market.get_fundamentals,
    "search_symbol": market.search_symbol,
    # Technical analysis
    "calc_macd": technical.calc_macd,
    "calc_rsi": technical.calc_rsi,
    "calc_bollinger": technical.calc_bollinger,
    "calc_kdj": technical.calc_kdj,
    "calc_atr": technical.calc_atr,
    "calc_all": technical.calc_all,
    # Screening
    "screen_by_fundamentals": screener.screen_by_fundamentals,
    "screen_technical": screener.screen_technical,
    # Analysis
    "compare_stocks": analyzer.compare_stocks,
    "analyze_trend": analyzer.analyze_trend,
    "get_summary": analyzer.get_summary,
    # China A-shares (akshare)
    "get_a_share_quote": china.get_a_share_quote,
    "get_a_share_historical": china.get_a_share_historical,
    "get_a_share_fundamentals": china.get_a_share_fundamentals,
    "screen_a_shares": china.screen_a_shares,
    "get_index_components": china.get_index_components,
}


# ─────────────────────────────────────────────────────────────
# MCP Handlers
# ─────────────────────────────────────────────────────────────


def handle_initialize(params: dict) -> dict:
    """Handle MCP initialize request."""
    return {
        "protocolVersion": "2024-11-05",
        "capabilities": {
            "tools": {
                "listChanged": True,
            },
        },
        "serverInfo": {
            "name": "stock-analysis-mcp",
            "version": "0.1.0",
        },
    }


def handle_tools_list() -> dict:
    """Handle tools/list request - return all available tools."""
    tools = [
        # ── Market Data ──
        {
            "name": "get_quote",
            "description": "Get real-time quote for a single stock symbol. Returns price, change, volume, market cap.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "Stock ticker (e.g. 'AAPL' for US, '000001.SZ' for China)",
                    }
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "get_quotes",
            "description": "Get real-time quotes for multiple stock symbols at once.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbols": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of stock tickers",
                    }
                },
                "required": ["symbols"],
            },
        },
        {
            "name": "get_historical",
            "description": "Get historical OHLCV (Open/High/Low/Close/Volume) price data.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Stock ticker"},
                    "period": {"type": "string", "description": "Period: 1d,5d,1mo,3mo,6mo,1y,2y,5y,10y,ytd,max (default 1mo)"},
                    "start": {"type": "string", "description": "Start date YYYY-MM-DD (overrides period)"},
                    "end": {"type": "string", "description": "End date YYYY-MM-DD"},
                    "interval": {"type": "string", "description": "Interval: 1m,2m,5m,15m,30m,60m,1h,1d,5d,1wk,1mo (default 1d)"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "get_fundamentals",
            "description": "Get fundamental data: P/E, EPS, ROE, market cap, dividend yield, debt/equity, analyst targets.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Stock ticker"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "search_symbol",
            "description": "Search for stock symbols by company name keyword.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Company name or partial symbol"},
                    "exchange": {"type": "string", "description": "Exchange: US, CHINA, ALL (default US)"},
                },
                "required": ["query"],
            },
        },
        # ── Technical Analysis ──
        {
            "name": "calc_macd",
            "description": "Calculate MACD (Moving Average Convergence Divergence) with crossovers.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Stock ticker"},
                    "period": {"type": "string", "description": "Data period (default 6mo)"},
                    "fast": {"type": "integer", "description": "Fast EMA period (default 12)"},
                    "slow": {"type": "integer", "description": "Slow EMA period (default 26)"},
                    "signal": {"type": "integer", "description": "Signal period (default 9)"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "calc_rsi",
            "description": "Calculate RSI (Relative Strength Index). Values >70 overbought, <30 oversold.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "period": {"type": "string"},
                    "window": {"type": "integer", "description": "RSI window (default 14)"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "calc_bollinger",
            "description": "Calculate Bollinger Bands. Position near upper band = overbought, near lower = oversold.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "period": {"type": "string"},
                    "window": {"type": "integer", "description": "MA window (default 20)"},
                    "num_std": {"type": "number", "description": "Std deviations (default 2.0)"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "calc_kdj",
            "description": "Calculate KDJ (stochastic variant popular in Chinese markets) with crossover signals.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "period": {"type": "string"},
                    "n": {"type": "integer", "description": "RSV period (default 9)"},
                    "m1": {"type": "integer", "description": "K multiplier (default 3)"},
                    "m2": {"type": "integer", "description": "D multiplier (default 3)"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "calc_atr",
            "description": "Calculate ATR (Average True Range) - measures market volatility.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "period": {"type": "string"},
                    "window": {"type": "integer", "description": "ATR period (default 14)"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "calc_all",
            "description": "Calculate all technical indicators (MACD, RSI, Bollinger, KDJ, ATR) in one call.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "period": {"type": "string"},
                },
                "required": ["symbol"],
            },
        },
        # ── Screening ──
        {
            "name": "screen_by_fundamentals",
            "description": "Screen stocks by fundamental criteria: market cap, P/E, ROE, debt/equity, dividend yield.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "min_market_cap": {"type": "number", "description": "Min market cap in USD (default 1B)"},
                    "max_pe": {"type": "number", "description": "Max P/E ratio (default 50)"},
                    "min_pe": {"type": "number", "description": "Min P/E ratio (default 0)"},
                    "min_roe": {"type": "number", "description": "Min ROE as decimal (default 0, e.g. 0.15 for 15%)"},
                    "max_debt_equity": {"type": "number", "description": "Max debt/equity (default 200)"},
                    "min_dividend_yield": {"type": "number", "description": "Min dividend yield as decimal (default 0, e.g. 0.02 for 2%)"},
                },
            },
        },
        {
            "name": "screen_technical",
            "description": "Screen stocks by technical criteria: price range, volume, trend direction.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "min_price": {"type": "number"},
                    "max_price": {"type": "number"},
                    "min_volume": {"type": "number"},
                    "trend": {"type": "string", "enum": ["bullish", "bearish", "any"]},
                    "period": {"type": "string"},
                },
            },
        },
        # ── Analysis ──
        {
            "name": "compare_stocks",
            "description": "Compare multiple stocks: performance, volatility, max drawdown, Sharpe ratio.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbols": {"type": "array", "items": {"type": "string"}, "description": "List of tickers"},
                    "period": {"type": "string"},
                },
                "required": ["symbols"],
            },
        },
        {
            "name": "analyze_trend",
            "description": "Analyze price trend with MA crossovers, trend strength, and recent signals.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "period": {"type": "string"},
                    "short_ma": {"type": "integer"},
                    "long_ma": {"type": "integer"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "get_summary",
            "description": "Comprehensive single-stock summary: price, trend, RSI, MACD, Bollinger, fundamentals.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "period": {"type": "string"},
                },
                "required": ["symbol"],
            },
        },
        # ── China A-shares (akshare) ──
        {
            "name": "get_a_share_quote",
            "description": "Get real-time quote for a China A-share stock (akshare). Requires direct internet access to Chinese data sources.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "A-share ticker (e.g. '000001' for Ping An, '600519' for Moutai). Can include suffix: '000001.SZ', '600519.SS'"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "get_a_share_historical",
            "description": "Get historical OHLCV data for China A-share stock.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "A-share ticker (e.g. '000001', '600519')"},
                    "period": {"type": "string", "description": "Period: daily, weekly, monthly (default daily)"},
                    "start": {"type": "string", "description": "Start date YYYYMMDD (default 20230101)"},
                    "end": {"type": "string", "description": "End date YYYYMMDD (default today)"},
                    "adjust": {"type": "string", "description": "qfq (forward-adjusted), hfq (unadjusted), or '' (default qfq)"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "get_a_share_fundamentals",
            "description": "Get fundamental data for China A-share: P/E, ROE, revenue growth, profit growth, etc.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "A-share ticker (e.g. '000001', '600519')"},
                },
                "required": ["symbol"],
            },
        },
        {
            "name": "screen_a_shares",
            "description": "Screen China A-shares by fundamentals: market cap, P/E, ROE. Returns top 50 matches.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "min_market_cap": {"type": "number", "description": "Minimum total market cap in CNY (default 50B)"},
                    "max_pe": {"type": "number", "description": "Maximum P/E ratio (default 50)"},
                    "min_roe": {"type": "number", "description": "Minimum ROE in % (default 0)"},
                    "trade_date": {"type": "string", "description": "Specific date YYYYMMDD (default latest trading day)"},
                },
            },
        },
        {
            "name": "get_index_components",
            "description": "Get constituent stocks of a China index (CSI 300, SSE Composite, etc.)",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Index code. 000300=CSI 300, 000001=SSE Composite (default 000300)"},
                },
            },
        },
    ]

    return {"tools": tools}


def handle_tools_call(params: dict) -> dict:
    """Handle tools/call request - execute a tool function."""
    name = params.get("name", "")
    arguments = params.get("arguments", {})

    if name not in TOOL_FUNCTIONS:
        return {"content": [{"type": "text", "text": json.dumps({"error": f"Unknown tool: {name}"})}]}

    try:
        func = TOOL_FUNCTIONS[name]
        result = func(**arguments)

        # Try to parse result as JSON for better display
        try:
            parsed = json.loads(result)
            text = json.dumps(parsed, indent=2, ensure_ascii=False)
        except Exception:
            text = str(result)

        return {
            "content": [
                {
                    "type": "text",
                    "text": text,
                }
            ]
        }
    except TypeError as e:
        # Missing or invalid argument
        return {"content": [{"type": "text", "text": json.dumps({"error": f"Invalid arguments: {e}", "tool": name, "provided": arguments})}]}
    except Exception as e:
        log.exception("Tool %s failed", name)
        return {"content": [{"type": "text", "text": json.dumps({"error": str(e), "tool": name})}]}


def handle_request(method: str, params: dict, req_id: Any) -> MCPResponse:
    """Route MCP requests to handlers."""
    if method == "initialize":
        return MCPResponse(id=req_id, result=handle_initialize(params))
    elif method == "tools/list":
        return MCPResponse(id=req_id, result=handle_tools_list())
    elif method == "tools/call":
        return MCPResponse(id=req_id, result=handle_tools_call(params))
    elif method in ("initialized", "shutdown"):
        # Notifications - no response needed
        return MCPResponse(id=None, result=None)
    else:
        return MCPResponse(
            id=req_id,
            error={"code": -32601, "message": f"Method not found: {method}"},
        )


async def read_message() -> Optional[dict]:
    """Read one JSON-RPC message from stdin."""
    try:
        line = sys.stdin.readline()
        if not line:
            return None
        return json.loads(line.strip())
    except Exception:
        return None


async def write_message(msg: MCPResponse) -> None:
    """Write one JSON-RPC message to stdout."""
    try:
        sys.stdout.write(msg.to_json() + "\n")
        sys.stdout.flush()
    except Exception:
        log.exception("Failed to write message")


async def run_server() -> None:
    """Run the MCP server main loop."""
    log.info("Stock Analysis MCP Server starting...")

    while True:
        message = await read_message()
        if message is None:
            log.info("Stdin closed, shutting down.")
            break

        method = message.get("method", "")
        params = message.get("params", {})
        req_id = message.get("id")

        try:
            response = handle_request(method, params, req_id)
            if response.id is not None:
                await write_message(response)
        except Exception:
            log.exception("Error handling %s", method)
            error_resp = MCPResponse(
                id=req_id,
                error={"code": -32603, "message": "Internal error"},
            )
            await write_message(error_resp)


def main() -> None:
    """Entry point."""
    try:
        asyncio.run(run_server())
    except KeyboardInterrupt:
        log.info("Server stopped.")


if __name__ == "__main__":
    main()
