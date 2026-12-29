# B2B Lead Intelligence MCP Server

Production-ready Model Context Protocol (MCP) server for B2B lead generation, maps intelligence, price collection, and currency conversion.

## Features
- Lead Finder (`maps_lead_finder.py`): B2B business discovery and lead intelligence.
- Price Collector (`price_collector.py`): Automated pricing and market data extraction.
- Currency Engine (`currency_engine.py`): Real-time currency conversion utilities.
- Billing & Access (`billing.py`): Token-based monetization and usage tracking.

## Endpoint
- URL: https://185.21.12.237.sslip.io/mcp
- Header: Authorization: Bearer <YOUR_API_KEY>

## Security
- Nginx reverse proxy with SSL/TLS and rate limiting (10r/s API, 2r/s Admin).
- Bearer token authentication with real-time per-key GoAccess analytics.
