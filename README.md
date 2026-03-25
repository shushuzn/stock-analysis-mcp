# Stock Analysis MCP Server

A **Model Context Protocol (MCP)** server that provides comprehensive stock market data analysis. Works with **OpenClaw**, Claude Desktop, and any MCP-compatible AI client.

## Features

### Market Data
- Real-time stock quotes (US & China A-shares)
- Historical OHLCV data
- Company fundamentals (P/E, EPS, ROE, debt/equity, dividends)
- Symbol search

### Technical Analysis
- **MACD** — Moving Average Convergence Divergence with crossover signals
- **RSI** — Relative Strength Index (overbought/oversold)
- **Bollinger Bands** — Price position relative to bands
- **KDJ** — Stochastic variant (popular in Chinese markets)
- **ATR** — Average True Range for volatility
- All indicators at once via `calc_all`

### Screening
- Screen by fundamentals (market cap, P/E, ROE, dividend yield)
- Screen by technical criteria (trend, RSI, volume)

### Analysis
- Multi-stock comparison with performance metrics
- Trend analysis with MA crossovers
- Comprehensive single-stock summary report

## Quick Start

### Install

```bash
cd stock-analysis-mcp
pip install -e .
```

### Run as MCP Server

```bash
python -m src.server
```

The server reads JSON-RPC messages from stdin and writes responses to stdout.
This is the standard MCP transport.

## Available Tools

| Tool | Description |
|------|-------------|
| `get_quote` | Real-time quote for one symbol |
| `get_quotes` | Real-time quotes for multiple symbols |
| `get_historical` | Historical OHLCV data |
| `get_fundamentals` | P/E, EPS, ROE, market cap, etc. |
| `search_symbol` | Search by company name |
| `calc_macd` | MACD with golden/death cross signals |
| `calc_rsi` | RSI (overbought >70, oversold <30) |
| `calc_bollinger` | Bollinger Bands position |
| `calc_kdj` | KDJ indicator with crossovers |
| `calc_atr` | Average True Range (volatility) |
| `calc_all` | All indicators in one call |
| `screen_by_fundamentals` | Filter by financial metrics |
| `screen_technical` | Filter by technical criteria |
| `compare_stocks` | Multi-stock comparison |
| `analyze_trend` | MA trend analysis |
| `get_summary` | Full stock report |

## Example Usage

### OpenClaw Agent

```json
{
  "tool": "get_summary",
  "arguments": {
    "symbol": "AAPL",
    "period": "6mo"
  }
}
```

### Python Client

```python
import json, subprocess

def call_mcp(tool: str, arguments: dict) -> dict:
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments}
    }
    proc = subprocess.Popen(
        ["python", "-m", "src.server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    out, _ = proc.communicate(json.dumps(request).encode())
    return json.loads(out.decode())

result = call_mcp("get_summary", {"symbol": "AAPL"})
```

## Data Sources

- **US stocks**: Yahoo Finance (via `yfinance`)
- **China A-shares**: `akshare` (planned)
- All data is from free public APIs; rate limits apply

## Requirements

- Python 3.10+
- `yfinance` >= 0.2.40
- `pandas` >= 2.0.0
- `numpy` >= 1.24.0
- `requests` >= 2.31.0

## License

MIT
