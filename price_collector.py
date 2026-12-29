# price_collector.py
from abc import ABC, abstractmethod
import os
import re
from typing import Any, Dict, List, Optional, Union

from currency_engine import convert_cny_to_target, fetch_live_currency_rates
from deep_translator import GoogleTranslator
from dotenv import load_dotenv
import httpx

load_dotenv()

RAPIDAPI_HOST = "1688-datahub.p.rapidapi.com"
SIMPLE_DETAIL_URL = f"https://{RAPIDAPI_HOST}/item_detail_simple"


def _normalize_url(raw_url: Any) -> str:
  if not raw_url:
    return ""
  s = str(raw_url).strip()
  if not s:
    return ""
  if s.startswith("//"):
    return f"https:{s}"
  if not s.startswith("http"):
    return f"https://{s}"
  return s


def extract_1688_item_id(url_or_id: Union[str, int, None]) -> str:
  """Извлекает числовой itemId из ссылки 1688 или возвращает строку, если передан ID."""
  if url_or_id is None:
    return ""
  raw = str(url_or_id).strip()
  if not raw:
    return ""
  if raw.isdigit():
    return raw

  match = re.search(r"/offer/(\d+)\.html", raw)
  if match:
    return match.group(1)

  match_param = re.search(r"(?:itemId|offerId|num_iid)=(\d+)", raw)
  if match_param:
    return match_param.group(1)

  digits = re.findall(r"\d{8,}", raw)
  return digits[0] if digits else ""


class BaseMarketplaceScraper(ABC):
  """Абстрактный базовый класс для любого парсера торговой площадки."""

  @abstractmethod
  def search_prices(
      self, query: str, max_results: int = 5
  ) -> List[Dict[str, Any]]:
    pass


class China1688AlibabaScraper(BaseMarketplaceScraper):
  """Профессиональный адаптер для 1688.com через RapidAPI (1688-datahub).

  Работает строго по целевому запросу пользователя, исключает мусор
  и фиксирует цены в базовых юанях (CNY) с поддержкой динамического расчета.
  """

  def __init__(self):
    self.api_token = (
        os.getenv("BULK_API_TOKEN") or os.getenv("RAPIDAPI_KEY") or ""
    ).strip()

  def _get_headers(self) -> Dict[str, str]:
    return {
        "X-RapidAPI-Key": self.api_token,
        "X-RapidAPI-Host": RAPIDAPI_HOST,
    }

  def _extract_items_from_response(self, data: Dict[str, Any]) -> List[Any]:
    res_content = data.get("result", {})
    if isinstance(res_content, dict):
      for key in [
          "resultList",
          "items",
          "data",
          "list",
          "products",
          "records",
      ]:
        if key in res_content and isinstance(res_content[key], list):
          return res_content[key]
    return []

  def verify_items_details(
      self,
      item_ids: Union[str, int, List[Union[str, int]]],
      translate_ru: bool = True,
      timeout: float = 20.0,
  ) -> Dict[str, Any]:
    """Проверяет одну или несколько карточек 1688 через эндпоинт /item_detail_simple.

    Возвращает словарь:
      {
        "ok": bool,
        "items": { "<item_id>": { ... } },
        "missing_ids": [ "<item_id>", ... ],
        "error": Optional[str],
      }
    """
    if isinstance(item_ids, (list, tuple, set)):
      raw_tokens = [str(x).strip() for x in item_ids if str(x).strip()]
    else:
      raw_tokens = [x.strip() for x in str(item_ids).split(",") if x.strip()]

    requested_ids: List[str] = []
    for token in raw_tokens:
      extracted = extract_1688_item_id(token)
      if extracted and extracted not in requested_ids:
        requested_ids.append(extracted)

    if not requested_ids:
      return {
          "ok": False,
          "error": "Не переданы корректные itemId или ссылки 1688.",
          "items": {},
          "missing_ids": [],
      }

    if not self.api_token:
      return {
          "ok": False,
          "error": "Не задан BULK_API_TOKEN / RAPIDAPI_KEY в .env файле.",
          "items": {},
          "missing_ids": requested_ids,
      }

    params = {"itemId": ",".join(requested_ids)}

    try:
      response = httpx.get(
          SIMPLE_DETAIL_URL,
          params=params,
          headers=self._get_headers(),
          timeout=timeout,
      )
      print(f"🔍 [1688 Detail API Status Code]: {response.status_code}")

      if response.status_code != 200:
        return {
            "ok": False,
            "error": f"HTTP {response.status_code}: {response.text}",
            "items": {},
            "missing_ids": requested_ids,
        }

      payload = response.json()
      result = payload.get("result") if isinstance(payload, dict) else {}
      if not isinstance(result, dict):
        result = {}

      status_info = result.get("status") if isinstance(result.get("status"), dict) else {}
      if status_info.get("code") not in (None, 200, "200"):
        return {
            "ok": False,
            "error": (
                f"API status {status_info.get('code')}: {status_info.get('data')}"
            ),
            "items": {},
            "missing_ids": requested_ids,
        }

      result_list = result.get("resultList")
      if not isinstance(result_list, list):
        result_list = self._extract_items_from_response(payload)

      translator = (
          GoogleTranslator(source="zh-CN", target="ru") if translate_ru else None
      )
      rates = fetch_live_currency_rates()
      verified: Dict[str, Dict[str, Any]] = {}

      for entry in result_list:
        if not isinstance(entry, dict):
          continue

        item = entry.get("item") if isinstance(entry.get("item"), dict) else entry
        delivery = (
            entry.get("delivery") if isinstance(entry.get("delivery"), dict) else {}
        )
        seller = entry.get("seller") if isinstance(entry.get("seller"), dict) else {}

        item_id = str(item.get("itemId") or "").strip()
        if not item_id:
          continue

        title_cn = str(
            item.get("title")
            or item.get("subject")
            or item.get("offerTitle")
            or ""
        ).strip()

        title_ru = title_cn
        if translator and title_cn:
          try:
            title_ru = translator.translate(title_cn)
          except Exception:
            title_ru = title_cn

        sku_obj = item.get("sku") if isinstance(item.get("sku"), dict) else {}
        def_obj = sku_obj.get("def") if isinstance(sku_obj.get("def"), dict) else {}

        raw_price = (
            def_obj.get("price")
            or item.get("price")
            or item.get("salePrice")
            or item.get("consignPrice")
        )
        raw_promo = def_obj.get("promotionPrice") or raw_price

        price_cny: Optional[float] = None
        if raw_price not in (None, ""):
          try:
            price_cny = round(float(raw_price), 2)
          except Exception:
            price_cny = None

        promo_price_cny: Optional[float] = None
        if raw_promo not in (None, ""):
          try:
            promo_price_cny = round(float(raw_promo), 2)
          except Exception:
            promo_price_cny = price_cny

        price_usd = (
            convert_cny_to_target(price_cny, "USD", rates)
            if price_cny is not None
            else None
        )

        ships_from_cn = str(delivery.get("shipsFrom") or "").strip()
        ships_from_ru = ships_from_cn
        if translator and ships_from_cn:
          try:
            ships_from_ru = translator.translate(ships_from_cn)
          except Exception:
            ships_from_ru = ships_from_cn

        store_id = str(seller.get("storeId") or "").strip()
        store_url = _normalize_url(seller.get("storeUrl"))
        is_factory = "/factory/" in store_url

        item_url = _normalize_url(item.get("itemUrl") or item.get("url"))
        if not item_url:
          item_url = f"https://detail.1688.com/offer/{item_id}.html"

        image_url = _normalize_url(item.get("image"))

        verified[item_id] = {
            "item_id": item_id,
            "title": title_ru,
            "title_cn": title_cn,
            "price_cny": price_cny,
            "promo_price_cny": promo_price_cny,
            "price_usd": price_usd,
            "sales": str(item.get("sales") or ""),
            "ships_from": ships_from_ru,
            "ships_from_cn": ships_from_cn,
            "store_id": store_id,
            "store_url": store_url,
            "is_factory": is_factory,
            "supplier": store_id or "1688 Verified Factory",
            "url": item_url,
            "image_url": image_url,
            "is_active": True,
            "source": "1688.com",
        }

      missing_ids = [iid for iid in requested_ids if iid not in verified]
      return {
          "ok": True,
          "items": verified,
          "missing_ids": missing_ids,
          "error": None,
      }

    except Exception as e:
      print(f"⚠️ Ошибка при проверке карточек 1688 RapidAPI: {e}")
      return {
          "ok": False,
          "error": str(e),
          "items": {},
          "missing_ids": requested_ids,
      }

  def search_prices(
      self, query: str, max_results: int = 15
  ) -> List[Dict[str, Any]]:
    results = []

    print(
        f"\n🇨🇳 [1688 Direct Parser] Запуск поиска по точному ключу: '{query}'"
    )

    if not self.api_token:
      print("⚠️ Ошибка: Не задан BULK_API_TOKEN в .env файле.")
      return []

    url = f"https://{RAPIDAPI_HOST}/item_search"

    params = {
        "q": query,
        "page": 1,
        "pageSize": max_results,
        "sort": "default",
    }

    try:
      response = httpx.get(
          url, params=params, headers=self._get_headers(), timeout=30.0
      )
      print(f"🔍 [API Status Code]: {response.status_code}")

      if response.status_code == 200:
        data = response.json()
        items = self._extract_items_from_response(data)
        print(f"📊 [Items found count]: {len(items)}")

        # Если по полной фразе items пуст — пробуем очищенный запрос без слов-мусора
        if not items:
          stop_words_q = {
              "куплю",
              "оптом",
              "опт",
              "купить",
              "и",
              "в",
              "на",
              "для",
              "от",
              "до",
          }
          short_words = [
              w
              for w in query.lower().split()
              if w not in stop_words_q and len(w) > 1
          ]
          short_query = " ".join(short_words[:3]).strip()
          if short_query and short_query != query.strip().lower():
            print(f"🔁 Повторный поиск по короткому ключу: '{short_query}'")
            params["q"] = short_query
            fb_response = httpx.get(
                url,
                params=params,
                headers=self._get_headers(),
                timeout=30.0,
            )
            print(f"🔍 [Fallback API Status Code]: {fb_response.status_code}")
            if fb_response.status_code == 200:
              items = self._extract_items_from_response(fb_response.json())
              print(f"📊 [Fallback items found count]: {len(items)}")

        translator = GoogleTranslator(source="zh-CN", target="ru")

        stop_words = [
            "кабель",
            "провод",
            "держатель",
            "кронштейн",
            "чехол",
            "флешка",
            "карта памяти",
            "зарядное",
            "игрушка",
            "детск",
        ]

        parsed_items = []
        rates = fetch_live_currency_rates()

        for wrapper in items:
          if not isinstance(wrapper, dict):
            continue

          item = (
              wrapper.get("item")
              if isinstance(wrapper.get("item"), dict)
              else wrapper
          )

          raw_title = (
              item.get("title")
              or item.get("subject")
              or item.get("offerTitle")
              or ""
          )

          if not raw_title:
            continue

          try:
            translated_title = translator.translate(str(raw_title))
          except Exception:
            translated_title = str(raw_title)

          title_lower = translated_title.lower()

          if any(sw in title_lower for sw in stop_words):
            continue

          price_cny = 0.0
          sku_obj = item.get("sku", {})
          if isinstance(sku_obj, dict):
            def_obj = sku_obj.get("def", {})
            if isinstance(def_obj, dict) and def_obj.get("price"):
              try:
                price_cny = float(def_obj.get("price"))
              except Exception:
                pass

          if price_cny <= 0:
            for p_key in [
                "price",
                "salePrice",
                "consignPrice",
                "amount",
                "unitPrice",
            ]:
              if p_key in item and item[p_key]:
                try:
                  price_cny = float(item[p_key])
                  break
                except Exception:
                  pass

          if price_cny <= 0.5:
            continue

          item_id = str(item.get("itemId") or "").strip()

          supplier_name = (
              item.get("supplier")
              or item.get("sellerName")
              or item.get("companyName")
              or "1688 Verified Factory"
          )

          item_url = item.get("itemUrl") or item.get("url") or ""
          if not item_url and item_id:
            item_url = f"https://detail.1688.com/offer/{item_id}.html"
          if not item_url:
            continue

          if not str(item_url).startswith("http"):
            item_url = (
                "https:" + item_url
                if str(item_url).startswith("//")
                else "https://www.1688.com"
            )

          if not item_id:
            item_id = extract_1688_item_id(item_url)

          moq_val = 1
          if isinstance(sku_obj, dict):
            def_obj = sku_obj.get("def", {})
            if isinstance(def_obj, dict) and def_obj.get("minOrder"):
              try:
                moq_val = int(def_obj.get("minOrder"))
              except Exception:
                pass

          price_usd = convert_cny_to_target(price_cny, "USD", rates)

          parsed_items.append({
              "item_id": item_id,
              "title": translated_title,
              "price_cny": round(price_cny, 2),
              "price_usd": price_usd,
              "moq": moq_val,
              "supplier": str(supplier_name),
              "url": str(item_url),
              "source": "1688.com",
          })

        results = parsed_items
      else:
        print(f"⚠️ [API Error Body]: {response.text}")
    except Exception as e:
      print(f"⚠️ Ошибка при запросе к 1688 RapidAPI: {e}")

    return results


def verify_1688_items_batch(
    item_ids: Union[str, int, List[Union[str, int]]],
    translate_ru: bool = True,
) -> Dict[str, Any]:
  """Функция-обёртка для батч-проверки карточек 1688 из других модулей."""
  scraper = China1688AlibabaScraper()
  return scraper.verify_items_details(item_ids, translate_ru=translate_ru)


class LocalMarketplacesScraper(BaseMarketplaceScraper):

  def search_prices(
      self, query: str, max_results: int = 5
  ) -> List[Dict[str, Any]]:
    return []


class MultiSourcePriceAggregator:

  def __init__(self):
    self.scrapers: List[BaseMarketplaceScraper] = [
        China1688AlibabaScraper(),
        LocalMarketplacesScraper(),
    ]

  def aggregate_prices(
      self, query: str, max_results: int = 10
  ) -> List[Dict[str, Any]]:
    all_prices = []
    for scraper in self.scrapers:
      try:
        found = scraper.search_prices(query, max_results=max_results)
        all_prices.extend(found)
      except Exception as e:
        print(f"⚠️ Ошибка в скрапере {scraper.__class__.__name__}: {e}")

    valid_prices = [
        p
        for p in all_prices
        if p.get("price_cny", 0) > 0 or p.get("price_usd", 0) > 0
    ]
    valid_prices.sort(
        key=lambda x: x.get("price_cny", x.get("price_usd", 0))
    )
    return valid_prices