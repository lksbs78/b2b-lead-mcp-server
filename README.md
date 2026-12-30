# B2B Lead Intelligence MCP Server

Production-ready Model Context Protocol (MCP) server for B2B lead generation, maps intelligence, 1688.com wholesale price collection, customs calculation, and real-time currency conversion.

## Features
- **Lead Finder (`maps_lead_finder.py`)**: B2B business discovery and local lead intelligence.
- **Price Collector (`price_collector.py`)**: Automated 1688.com wholesale pricing and market data extraction.
- **Currency Engine (`currency_engine.py`)**: Real-time currency conversion utilities.
- **Billing & Access (`billing.py`)**: Pay-per-call token monetization with automated crypto top-ups.

## Pricing (Pay-Per-Call)

| Tool | Price per Call (USD) | Description |
| :--- | :--- | :--- |
| `calculate_customs` | **$0.00 (Free)** | Customs duty & landed cost calculation |
| `find_local_leads` | **$0.02** | B2B local business discovery & lead data |
| `search_1688_prices` | **$0.03** | Search wholesale prices on 1688.com |
| `verify_1688_items` | **$0.05** | Verify 1688.com product listings & pricing |

## Quick Start & Payment

1. **Connect to the MCP Endpoint**
   - **URL:** `https://b2b-lead-mcp.win/mcp`
   - **Header:** `Authorization: Bearer <YOUR_API_KEY>`

2. **Try for Free**
   Call `calculate_customs` with no API key required to verify connectivity.

3. **Top Up & Get Your API Key (Automated Crypto Billing)**
   We support instant automated balance top-ups via:
   - **USDT (Tron / TRC-20)** — via `topup_with_trc20`
   - **USDC (Base Network)** — via `topup_with_base_usdc`

   Send your deposit and call the corresponding top-up tool with your `tx_hash`. Leave `api_key` empty to automatically generate a new `b2b_...` key credited with your deposit.

## Security
- Nginx reverse proxy with SSL/TLS and rate limiting (10r/s API, 2r/s Admin).
- Bearer token authentication with real-time per-key GoAccess analytics.