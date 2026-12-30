# mcp_server.py
# B2B Trade & Lead Intelligence MCP Server (Billing + USDT TRC-20 + USDC Base)

from typing import Any, Dict
from dotenv import load_dotenv
from fastmcp import FastMCP

from price_collector import China1688AlibabaScraper, verify_1688_items_batch
from maps_lead_finder import MapsLeadFinder
from billing import (
    charge_for_tool,
    TOOL_PRICES_USD,
    PLATFORM_WALLET_TRC20,
    PLATFORM_WALLET_BASE,
    verify_and_topup_trc20,
    verify_and_topup_base_usdc,
)

load_dotenv()

mcp = FastMCP(
    name="B2B Trade & Lead Intelligence",
    instructions=(
        "B2B intelligence server: search wholesale prices and verify factories on 1688.com, "
        "find local business leads, and calculate landed customs cost. "
        "Pricing (USD per call): calculate_customs — free ($0.00), "
        "find_local_leads — $0.02, search_1688_prices — $0.03, verify_1688_items — $0.05. "
        "Paid tools require the api_key parameter."
    ),
)

scraper_1688 = China1688AlibabaScraper()


@mcp.tool
def search_1688_prices(
    query: str,
    api_key: str,
    max_results: int = 10,
) -> Dict[str, Any]:
    """
    Searches wholesale products on 1688.com by keyword.
    Cost: $0.03 per call. Requires api_key.

    Args:
        query: Search query (e.g., 'wireless earbuds').
        api_key: Your API key for billing.
        max_results: Maximum number of results (1 to 20, default 10).
    """
    if not query or not query.strip():
        return {
            "ok": False,
            "error": "Empty query. Provide 'query' with a product name.",
        }

    billing = charge_for_tool(api_key, "search_1688_prices")
    if not billing["ok"]:
        return billing

    limit = max(1, min(int(max_results), 20))
    try:
        items = scraper_1688.search_prices(query=query.strip(), max_results=limit)
        items = items[:limit]
        return {
            "ok": True,
            "query": query.strip(),
            "count": len(items),
            "items": items,
            "billing": {
                "charged_usd": billing["charged_usd"],
                "balance_remaining_usd": billing["balance_remaining_usd"],
            },
        }
    except Exception as e:
        return {
            "ok": False,
            "error": (
                f"Не удалось выполнить поиск на 1688: {e}. "
                "Check that BULK_API_TOKEN or RAPIDAPI_KEY is set in .env."
            ),
            "billing": {
                "charged_usd": billing["charged_usd"],
                "balance_remaining_usd": billing["balance_remaining_usd"],
            },
        }


@mcp.tool
def verify_1688_items(
    item_ids: str,
    api_key: str,
    translate_ru: bool = True,
) -> Dict[str, Any]:
    """
    Verifies availability, real price, promo price, sales, and factory status
    for one or more product listings on 1688.com.
    Cost: $0.05 per call. Requires api_key.

    Args:
        item_ids: One or more comma-separated 1688 itemId values or listing URLs.
        api_key: Your API key for billing.
        translate_ru: Whether to translate product titles and shipping city into Russian.
    """
    if not item_ids or not item_ids.strip():
        return {
            "ok": False,
            "error": "No item_ids provided. Specify comma-separated product IDs or offer/....html URLs.",
        }

    billing = charge_for_tool(api_key, "verify_1688_items")
    if not billing["ok"]:
        return billing

    result = verify_1688_items_batch(item_ids=item_ids, translate_ru=translate_ru)
    result["billing"] = {
        "charged_usd": billing["charged_usd"],
        "balance_remaining_usd": billing["balance_remaining_usd"],
    }
    if not result.get("ok"):
        result["error"] = (
            f"1688 item verification error: {result.get('error')}. "
            "Verify that valid IDs/URLs are provided and the RapidAPI key in .env is active."
        )
    return result


@mcp.tool
def find_local_leads(
    query: str,
    location: str,
    api_key: str,
) -> Dict[str, Any]:
    """
    Finds local companies (B2B leads) in the specified city or region.
    Cost: $0.02 per call. Requires api_key.

    Args:
        query: Business niche or type (e.g., 'auto repair', 'dental clinic').
        location: City or region to search (e.g., 'Austin', 'London').
        api_key: Your API key for billing.
    """
    if not query.strip() or not location.strip():
        return {
            "ok": False,
            "error": "Both 'query' (niche) and 'location' (city) parameters are required.",
        }

    billing = charge_for_tool(api_key, "find_local_leads")
    if not billing["ok"]:
        return billing

    try:
        leads = MapsLeadFinder.search_local_businesses(query=query.strip(), location=location.strip())
        return {
            "ok": True,
            "query": query.strip(),
            "location": location.strip(),
            "count": len(leads),
            "leads": leads,
            "billing": {
                "charged_usd": billing["charged_usd"],
                "balance_remaining_usd": billing["balance_remaining_usd"],
            },
        }
    except Exception as e:
        return {
            "ok": False,
            "error": f"Error searching local leads: {e}. Try simplifying your query or retrying.",
            "billing": {
                "charged_usd": billing["charged_usd"],
                "balance_remaining_usd": billing["balance_remaining_usd"],
            },
        }


@mcp.tool
def calculate_customs(
    base_price_usd: float,
    freight_usd: float,
    hs_code: str,
    duty_rate: float = 0.10,
    vat_rate: float = 0.20,
) -> Dict[str, Any]:
    """
    Calculates the landed cost of an imported product including freight, duty, and VAT (free).
    Cost: $0.00 (no api_key required).

    Args:
        base_price_usd: Base product price in USD.
        freight_usd: Shipping (freight) cost in USD.
        hs_code: Product HS Code.
        duty_rate: Duty rate as a decimal (default 0.10 = 10%).
        vat_rate: VAT rate as a decimal (default 0.20 = 20%).
    """
    if base_price_usd < 0 or freight_usd < 0:
        return {
            "ok": False,
            "error": "Product price and freight cost cannot be negative.",
        }

    cif_usd = base_price_usd + freight_usd
    duty_usd = cif_usd * duty_rate
    vat_usd = (cif_usd + duty_usd) * vat_rate
    total_landed_cost_usd = cif_usd + duty_usd + vat_usd

    return {
        "ok": True,
        "hs_code": hs_code.strip(),
        "cif_usd": round(cif_usd, 2),
        "duty_usd": round(duty_usd, 2),
        "vat_usd": round(vat_usd, 2),
        "total_landed_cost_usd": round(total_landed_cost_usd, 2),
        "billing": {
            "charged_usd": 0.0,
            "balance_remaining_usd": None,
        },
    }


@mcp.tool
def get_pricing() -> Dict[str, Any]:
    """Returns the current price list for all server tools in USD."""
    return {
        "ok": True,
        "currency": "USD",
        "prices_per_call": TOOL_PRICES_USD,
        "payment_methods": ["USDT (TRC-20)", "USDC (Base / x402)"],
    }


@mcp.tool
def get_payment_info() -> Dict[str, Any]:
    """Returns wallet details for self-service balance top-up (USDT TRC-20 and USDC Base)."""
    return {
        "ok": True,
        "methods": [
            {
                "network": "Tron (TRC-20)",
                "token": "USDT",
                "wallet_address": PLATFORM_WALLET_TRC20,
                "verify_tool": "topup_with_trc20",
            },
            {
                "network": "Base",
                "token": "USDC",
                "wallet_address": PLATFORM_WALLET_BASE or "not_configured",
                "verify_tool": "topup_with_base_usdc",
            },
        ],
        "instructions": (
            "Send any amount to one of the listed addresses and call the corresponding "
            "verification tool with your tx_hash. If api_key is omitted, the server will "
            "automatically create and return a new key."
        ),
    }


@mcp.tool
def topup_with_trc20(tx_hash: str, api_key: str = "") -> Dict[str, Any]:
    """
    Verifies a USDT (TRC-20) transfer on the Tron blockchain and tops up the balance.
    If api_key is omitted, creates a new API key and credits the amount to it.

    Args:
        tx_hash: Full transaction hash on the Tron network.
        api_key: Existing API key (optional for first-time top-up).
    """
    return verify_and_topup_trc20(tx_hash=tx_hash, api_key=api_key or None)


@mcp.tool
def topup_with_base_usdc(tx_hash: str, api_key: str = "") -> Dict[str, Any]:
    """
    Verifies a USDC transfer on the Base network and tops up the balance.
    If api_key is omitted, creates a new API key and credits the amount to it.

    Args:
        tx_hash: Full transaction hash on the Base network (0x...).
        api_key: Existing API key (optional for first-time top-up).
    """
    return verify_and_topup_base_usdc(tx_hash=tx_hash, api_key=api_key or None)


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8001)