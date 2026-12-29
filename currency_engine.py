# currency_engine.py
import requests
from datetime import datetime, timedelta

# Кэш в памяти, чтобы не делать лишних запросов к API каждую секунду
_RATES_CACHE = {
    "data": None,
    "last_updated": None
}

def fetch_live_currency_rates() -> dict:
    """
    Получает актуальные курсы валют относительно USD (включая CNY, RUB, KGS, KZT).
    Обновляет данные не чаще 1 раза в час, при сбое использует кэш или безопасные заглушки.
    """
    global _RATES_CACHE
    now = datetime.now()
    
    # Если кэш свежий (менее 1 часа), возвращаем его
    if _RATES_CACHE["data"] and _RATES_CACHE["last_updated"] and (now - _RATES_CACHE["last_updated"] < timedelta(hours=1)):
        return _RATES_CACHE["data"]

    try:
        # Используем надежный биржевой источник Open Exchange Rates
        url = "https://open.er-api.com/v6/latest/USD"
        response = requests.get(url, timeout=4)
        if response.status_code == 200:
            data = response.json().get("rates", {})
            rates = {
                "USD_RUB": round(data.get("RUB", 92.5), 2),
                "USD_KGS": round(data.get("KGS", 89.5), 2),
                "USD_KZT": round(data.get("KZT", 450.0), 2),
                "USD_CNY": round(data.get("CNY", 7.23), 2),
                "USD_EUR": round(data.get("EUR", 0.92), 2),
                "status": "LIVE (Биржа актуальна)",
                "updated_at": now.strftime("%Y-%m-%d %H:%M")
            }
            _RATES_CACHE["data"] = rates
            _RATES_CACHE["last_updated"] = now
            return rates
    except Exception:
        pass

    # Если сеть недоступна, возвращаем fallback-кэш или дефолтные значения
    if _RATES_CACHE["data"]:
        _RATES_CACHE["data"]["status"] = "OFFLINE (Используется кэш)"
        return _RATES_CACHE["data"]

    return {
        "USD_RUB": 92.50,
        "USD_KGS": 89.50,
        "USD_KZT": 450.00,
        "USD_CNY": 7.23,
        "USD_EUR": 0.92,
        "status": "OFFLINE (Базовые кросс-курсы)",
        "updated_at": now.strftime("%Y-%m-%d %H:%M")
    }

def convert_cny_to_target(price_cny: float, target_currency: str, rates: dict = None) -> float:
    """
    Конвертирует цену из юаней (CNY) в целевую валюту (USD, RUB, KGS, KZT, EUR).
    """
    if not rates:
        rates = fetch_live_currency_rates()
    
    # Кросс-курс: сначала переводим CNY в USD, затем из USD в целевую валюту
    cny_per_usd = rates.get("USD_CNY", 7.23)
    if cny_per_usd <= 0:
        cny_per_usd = 7.23
        
    price_usd = price_cny / cny_per_usd
    
    if target_currency == "CNY":
        return round(price_cny, 2)
    elif target_currency == "USD":
        return round(price_usd, 2)
    elif target_currency == "RUB":
        return round(price_usd * rates.get("USD_RUB", 92.5), 2)
    elif target_currency == "KGS":
        return round(price_usd * rates.get("USD_KGS", 89.5), 2)
    elif target_currency == "KZT":
        return round(price_usd * rates.get("USD_KZT", 450.0), 2)
    elif target_currency == "EUR":
        return round(price_usd * rates.get("USD_EUR", 0.92), 2)
    
    return round(price_usd, 2)