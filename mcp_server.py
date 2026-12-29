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
        "Сервер для B2B-разведки: поиск оптовых цен и проверка фабрик на 1688.com, "
        "поиск локальных бизнес-лидов и расчёт таможенной стоимости. "
        "Тарифы (USD за вызов): calculate_customs — бесплатно ($0.00), "
        "find_local_leads — $0.02, search_1688_prices — $0.03, verify_1688_items — $0.05. "
        "Для платных инструментов требуется параметр api_key."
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
    Ищет оптовые товары на китайской площадке 1688.com по ключевому запросу.
    Стоимость: $0.03 за вызов. Требуется api_key.

    Args:
        query: Поисковый запрос (например, 'беспроводные наушники').
        api_key: Ваш API-ключ для оплаты вызова.
        max_results: Максимальное количество результатов (от 1 до 20, по умолчанию 10).
    """
    if not query or not query.strip():
        return {
            "ok": False,
            "error": "Пустой запрос. Передайте непустой параметр 'query' с названием товара.",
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
                "Проверьте, что в .env задан корректный BULK_API_TOKEN или RAPIDAPI_KEY."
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
    Проверяет актуальность, реальную цену, промо-цену, продажи и статус фабрики
    для одной или нескольких карточек товара на 1688.com.
    Стоимость: $0.05 за вызов. Требуется api_key.

    Args:
        item_ids: Один или несколько itemId или URL-ссылок 1688 через запятую.
        api_key: Ваш API-ключ для оплаты вызова.
        translate_ru: Переводить ли названия товаров и город отправки на русский язык.
    """
    if not item_ids or not item_ids.strip():
        return {
            "ok": False,
            "error": "Не переданы item_ids. Укажите ID товара или полную ссылку offer/....html через запятую.",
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
            f"Ошибка проверки карточек 1688: {result.get('error')}. "
            "Убедитесь, что переданы корректные ID/ссылки и активен ключ RapidAPI в .env."
        )
    return result


@mcp.tool
def find_local_leads(
    query: str,
    location: str,
    api_key: str,
) -> Dict[str, Any]:
    """
    Ищет локальные компании (B2B-лиды) в указанном городе/регионе.
    Стоимость: $0.02 за вызов. Требуется api_key.

    Args:
        query: Ниша или тип бизнеса (например, 'автосервис', 'стоматология').
        location: Город или регион поиска (например, 'Бишкек', 'Алматы').
        api_key: Ваш API-ключ для оплаты вызова.
    """
    if not query.strip() or not location.strip():
        return {
            "ok": False,
            "error": "Оба параметра 'query' (ниша) и 'location' (город) обязательны.",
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
            "error": f"Ошибка при поиске локальных лидов: {e}. Попробуйте упростить запрос или повторить позже.",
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
    Бесплатно рассчитывает итоговую стоимость импортного товара с учётом фрахта, пошлины и НДС.
    Стоимость: $0.00 (api_key не требуется).

    Args:
        base_price_usd: Базовая стоимость товара в USD.
        freight_usd: Стоимость доставки (фрахта) в USD.
        hs_code: Код ТН ВЭД товара (HS Code).
        duty_rate: Ставка пошлины в долях (по умолчанию 0.10 = 10%).
        vat_rate: Ставка НДС в долях (по умолчанию 0.20 = 20%).
    """
    if base_price_usd < 0 or freight_usd < 0:
        return {
            "ok": False,
            "error": "Стоимость товара и доставки не может быть отрицательной.",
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
    """Возвращает актуальный прайс-лист всех инструментов сервера в USD."""
    return {
        "ok": True,
        "currency": "USD",
        "prices_per_call": TOOL_PRICES_USD,
        "payment_methods": ["USDT (TRC-20)", "USDC (Base / x402)"],
    }


@mcp.tool
def get_payment_info() -> Dict[str, Any]:
    """Возвращает реквизиты для самостоятельного пополнения баланса (USDT TRC-20 и USDC Base)."""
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
            "Переведите любую сумму на один из указанных адресов и вызовите соответствующий "
            "инструмент проверки, передав tx_hash. Если api_key не передан, сервер создаст "
            "и вернёт новый ключ автоматически."
        ),
    }


@mcp.tool
def topup_with_trc20(tx_hash: str, api_key: str = "") -> Dict[str, Any]:
    """
    Проверяет перевод USDT (TRC-20) в блокчейне Tron и пополняет баланс.
    Если api_key не указан — создаёт новый API-ключ и зачисляет сумму на него.

    Args:
        tx_hash: Полный хэш транзакции в сети Tron.
        api_key: Действующий API-ключ (необязательно для первого пополнения).
    """
    return verify_and_topup_trc20(tx_hash=tx_hash, api_key=api_key or None)


@mcp.tool
def topup_with_base_usdc(tx_hash: str, api_key: str = "") -> Dict[str, Any]:
    """
    Проверяет перевод USDC в сети Base и пополняет баланс.
    Если api_key не указан — создаёт новый API-ключ и зачисляет сумму на него.

    Args:
        tx_hash: Полный хэш транзакции в сети Base (0x...).
        api_key: Действующий API-ключ (необязательно для первого пополнения).
    """
    return verify_and_topup_base_usdc(tx_hash=tx_hash, api_key=api_key or None)


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8001)