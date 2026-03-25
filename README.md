# Stock Analysis MCP Server

A **Model Context Protocol (MCP)** server providing comprehensive stock market data for US and China A-share markets. Works with **OpenClaw**, Claude Desktop, and any MCP-compatible AI client.

## Features

### Market Data
- **US stocks**: Real-time quotes via **Stooq** (NYSE/NASDAQ), historical via yfinance
- **China A-shares**: Real-time quotes via **Tencent Finance API** (SSE/CSI), fundamentals via akshare
- Historical OHLCV, company fundamentals, symbol search

### Technical Analysis
- **MACD** — Moving Average Convergence Divergence with golden/death cross signals
- **RSI** — Relative Strength Index (overbought >70, oversold <30)
- **Bollinger Bands** — Price position relative to bands
- **KDJ** — Stochastic variant (popular in Chinese markets)
- **ATR** — Average True Range for volatility
- All indicators at once via `calc_all`

### Screening & Analysis
- Screen by fundamentals (market cap, P/E, ROE, dividend yield)
- Screen by technical criteria (trend, RSI, volume)
- Multi-stock comparison with Sharpe ratio, max drawdown, volatility
- Trend analysis with MA crossovers
- Comprehensive single-stock summary report

## Quick Start

```bash
pip install -e .
python -m src.server
```

The server speaks JSON-RPC 2.0 over stdin/stdout — the standard MCP transport.

## Available Tools (21 total)

### Market Data
| Tool | Description | Source |
|------|-------------|--------|
| `get_quote` | Real-time quote for one symbol | Stooq (US) / Tencent (CN) |
| `get_quotes` | Real-time quotes for multiple symbols | Stooq (US) / Tencent (CN) |
| `get_historical` | Historical OHLCV data | yfinance (US) / demo (CN) |
| `get_fundamentals` | P/E, EPS, ROE, market cap, etc. | yfinance (US) / demo (CN) |
| `search_symbol` | Search by company name | yfinance (US) / demo index |

### China A-Shares
| Tool | Description | Source |
|------|-------------|--------|
| `get_a_share_quote` | Real-time A-share quote | Tencent Finance API |
| `get_a_share_historical` | Historical OHLCV for A-shares | akshare (direct internet) |
| `get_a_share_fundamentals` | A-share fundamentals | akshare / demo |
| `screen_a_shares` | Screen A-shares by criteria | akshare / demo |
| `get_index_components` | CSI 300, SSE Composite constituents | akshare / demo |

### Technical Analysis
| Tool | Description |
|------|-------------|
| `calc_macd` | MACD with golden/death cross signals |
| `calc_rsi` | RSI (overbought >70, oversold <30) |
| `calc_bollinger` | Bollinger Bands position |
| `calc_kdj` | KDJ indicator with crossovers |
| `calc_atr` | Average True Range (volatility) |
| `calc_all` | All indicators in one call |

### Screening & Analysis
| Tool | Description |
|------|-------------|
| `screen_by_fundamentals` | Filter US stocks by financial metrics |
| `screen_technical` | Filter US stocks by technical criteria |
| `compare_stocks` | Multi-stock performance comparison |
| `analyze_trend` | MA crossover trend analysis |
| `get_summary` | Full stock report |

## Data Sources & Network

```
US Quotes    → Stooq (stooq.com)     ✅ through HTTP proxy
China Quotes → Tencent (qt.gtimg.cn) ✅ through HTTP proxy
US History  → Yahoo Finance (yfinance) ⚠️ needs direct access
CN History  → akshare (eastmoney)   ⚠️ needs direct access
akshare     → eastmoney, Sina, etc. ⚠️ needs direct access
```

When all network sources are unreachable, tools automatically fall back to **realistic demo data** — no error, just simulated values. A `"source"` field in every response shows where the data came from.

### Requirements

- Python 3.10+
- `yfinance` >= 0.2.40
- `akshare` >= 1.14.0 (optional, for China historical/fundamentals)
- `pandas` >= 2.0.0
- `numpy` >= 1.24.0
- `requests` >= 2.31.0

## OpenClaw Integration

Add to your OpenClaw config (`~/.openclaw.json`):

```json
{
  "mcp": {
    "servers": {
      "stock-analysis": {
        "command": "python",
        "args": ["-m", "src.server"],
        "cwd": "/path/to/stock-analysis-mcp"
      }
    }
  }
}
```

Or use the CLI (if OpenClaw is initialized):

```bash
openclaw mcp add stock-analysis python -m src.server
```

## Example: Get a China A-Share Quote

```python
import json, subprocess

def call(tool, args):
    req = {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":tool,"arguments":args}}
    proc = subprocess.Popen(
        ["python", "-m", "src.server"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    out, _ = proc.communicate(json.dumps(req).encode())
    return json.loads(out.decode())["result"]["content"][0]["text"]

# China A-share (Tencent Finance)
print(call("get_a_share_quote", {"symbol": "600519"}))

# US stock (Stooq)
print(call("get_quote", {"symbol": "NVDA"}))

# Technical analysis
print(call("calc_all", {"symbol": "AAPL", "period": "3mo"}))
```

## License

MIT
