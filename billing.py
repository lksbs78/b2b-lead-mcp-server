# billing.py
# API-ключи, баланс и авто-пополнение USDT (TRC-20) + USDC (Base)

import os
import secrets
import sqlite3
from typing import Any, Dict, Optional

import requests

DB_PATH = "billing.db"

# --- НАСТРОЙКИ TRON (USDT TRC-20) ---
PLATFORM_WALLET_TRC20 = os.getenv(
    "USDT_TRC20_WALLET", "TDEC5v4p1oRVuMQyQTKAgik9SBHt8ktczJ"
).strip()
USDT_TRC20_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"

# --- НАСТРОЙКИ BASE (USDC) ---
PLATFORM_WALLET_BASE = os.getenv("USDC_BASE_WALLET", "").strip()
USDC_BASE_CONTRACT = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
ERC20_TRANSFER_TOPIC = (
    "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
)
BASE_RPC_URL = "https://mainnet.base.org"

TOOL_PRICES_USD = {
    "calculate_customs": 0.00,
    "find_local_leads": 0.02,
    "search_1688_prices": 0.03,
    "verify_1688_items": 0.05,
}


def init_billing_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS api_keys (
            api_key TEXT PRIMARY KEY,
            owner TEXT,
            balance_usd REAL DEFAULT 0.0,
            total_calls INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS used_crypto_tx (
            tx_hash TEXT PRIMARY KEY,
            api_key TEXT,
            amount_usdt REAL,
            used_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def create_api_key(owner: str = "client", initial_balance: float = 0.0) -> str:
    """Создает новый API-ключ с начальным балансом."""
    init_billing_db()
    key = "b2b_" + secrets.token_hex(16)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "INSERT INTO api_keys (api_key, owner, balance_usd) VALUES (?, ?, ?)",
        (key, owner, round(initial_balance, 4)),
    )
    conn.commit()
    conn.close()
    return key


def charge_for_tool(api_key: str, tool_name: str) -> Dict[str, Any]:
    """Проверяет ключ и списывает стоимость вызова."""
    price = TOOL_PRICES_USD.get(tool_name, 0.0)
    if price == 0.0:
        return {"ok": True, "charged_usd": 0.0, "balance_remaining_usd": None}

    if not api_key or not api_key.strip():
        return {
            "ok": False,
            "error": (
                f"Требуется api_key для вызова '{tool_name}' (стоимость: ${price:.2f}). "
                "Пополните баланс через USDT (TRC-20) или USDC (Base) и получите ключ."
            ),
        }

    init_billing_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT balance_usd FROM api_keys WHERE api_key = ?", (api_key.strip(),))
    row = c.fetchone()

    if not row:
        conn.close()
        return {
            "ok": False,
            "error": (
                "Неверный api_key. Проверьте ключ или получите новый через "
                f"topup_with_trc20 / topup_with_base_usdc. Стоимость '{tool_name}': ${price:.2f}."
            ),
        }

    balance = float(row[0])
    if balance < price:
        conn.close()
        return {
            "ok": False,
            "error": (
                f"Недостаточно средств на балансе. Требуется: ${price:.2f}, "
                f"доступно: ${balance:.2f}. Пополните баланс (USDT TRC-20 / USDC Base)."
            ),
        }

    new_balance = round(balance - price, 4)
    c.execute(
        "UPDATE api_keys SET balance_usd = ?, total_calls = total_calls + 1 WHERE api_key = ?",
        (new_balance, api_key.strip()),
    )
    conn.commit()
    conn.close()

    return {
        "ok": True,
        "charged_usd": price,
        "balance_remaining_usd": new_balance,
    }


def _is_tx_used(tx_hash: str) -> bool:
    init_billing_db()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT tx_hash FROM used_crypto_tx WHERE tx_hash = ?", (tx_hash,))
    exists = c.fetchone() is not None
    conn.close()
    return exists


def verify_and_topup_trc20(
    tx_hash: str, api_key: Optional[str] = None
) -> Dict[str, Any]:
    """
    Строго проверяет входящий перевод USDT (TRC-20) через TronGrid API.
    Если api_key не передан — создаёт новый ключ и зачисляет сумму на него.
    """
    clean_tx = (tx_hash or "").strip()
    if len(clean_tx) < 32:
        return {
            "ok": False,
            "error": "Некорректный формат tx_hash. Передайте полный хэш транзакции Tron (64 символа).",
        }

    if _is_tx_used(clean_tx):
        return {
            "ok": False,
            "error": "Эта транзакция уже была использована для пополнения баланса.",
        }

    found_amount: Optional[float] = None
    try:
        url = (
            f"https://api.trongrid.io/v1/accounts/{PLATFORM_WALLET_TRC20}"
            f"/transactions/trc20?contract_address={USDT_TRC20_CONTRACT}&limit=50"
        )
        headers = {}
        trongrid_key = os.getenv("TRONGRID_API_KEY", "").strip()
        if trongrid_key:
            headers["TRON-PRO-API-KEY"] = trongrid_key

        res = requests.get(url, headers=headers, timeout=8)
        if res.status_code != 200:
            return {
                "ok": False,
                "error": f"Ошибка при проверке в TronGrid (HTTP {res.status_code}). Попробуйте через минуту.",
            }

        for tx in res.json().get("data", []):
            if (
                tx.get("transaction_id") == clean_tx
                and tx.get("to") == PLATFORM_WALLET_TRC20
            ):
                found_amount = round(float(tx.get("value", 0)) / 1_000_000, 4)
                break
    except Exception as e:
        return {
            "ok": False,
            "error": f"Не удалось связаться с блокчейном Tron: {e}. Повторите попытку позже.",
        }

    if found_amount is None or found_amount <= 0:
        return {
            "ok": False,
            "error": (
                "Транзакция USDT (TRC-20) на наш кошелёк не найдена. "
                "Убедитесь, что перевод завершён, указана сеть TRC-20 и прошло 1–2 минуты."
            ),
        }

    init_billing_db()
    target_key = (api_key or "").strip()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    if target_key:
        c.execute("SELECT balance_usd FROM api_keys WHERE api_key = ?", (target_key,))
        row = c.fetchone()
        if not row:
            conn.close()
            return {
                "ok": False,
                "error": (
                    "Указанный api_key не найден. Оставьте api_key пустым, "
                    "чтобы автоматически создать новый ключ и зачислить на него перевод."
                ),
            }
        new_balance = round(float(row[0]) + found_amount, 4)
        c.execute(
            "UPDATE api_keys SET balance_usd = ? WHERE api_key = ?",
            (new_balance, target_key),
        )
    else:
        target_key = "b2b_" + secrets.token_hex(16)
        new_balance = found_amount
        c.execute(
            "INSERT INTO api_keys (api_key, owner, balance_usd) VALUES (?, ?, ?)",
            (target_key, "trc20_auto", new_balance),
        )

    c.execute(
        "INSERT INTO used_crypto_tx (tx_hash, api_key, amount_usdt) VALUES (?, ?, ?)",
        (clean_tx, target_key, found_amount),
    )
    conn.commit()
    conn.close()

    return {
        "ok": True,
        "api_key": target_key,
        "credited_usd": found_amount,
        "balance_usd": new_balance,
        "tx_hash": clean_tx,
        "network": "Tron (TRC-20)",
        "message": f"Успешно зачислено ${found_amount:.2f} (USDT TRC-20). Сохраните ваш api_key!",
    }


def verify_and_topup_base_usdc(
    tx_hash: str, api_key: Optional[str] = None
) -> Dict[str, Any]:
    """
    Проверяет входящий перевод USDC в сети Base через публичный RPC (без API-ключей).
    Если api_key не передан — создаёт новый ключ и зачисляет сумму на него.
    """
    if not PLATFORM_WALLET_BASE:
        return {
            "ok": False,
            "error": "Приём USDC (Base) временно не настроен (не задан USDC_BASE_WALLET в .env).",
        }

    clean_tx = (tx_hash or "").strip().lower()
    if not clean_tx.startswith("0x") or len(clean_tx) != 66:
        return {
            "ok": False,
            "error": "Некорректный формат tx_hash для Base. Передайте полный хэш (0x... длиной 66 символов).",
        }

    if _is_tx_used(clean_tx):
        return {
            "ok": False,
            "error": "Эта транзакция уже была использована для пополнения баланса.",
        }

    found_amount: Optional[float] = None
    try:
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "eth_getTransactionReceipt",
            "params": [clean_tx],
        }
        res = requests.post(BASE_RPC_URL, json=payload, timeout=10)
        if res.status_code != 200:
            return {
                "ok": False,
                "error": f"Ошибка RPC сети Base (HTTP {res.status_code}). Попробуйте через минуту.",
            }

        receipt = res.json().get("result")
        if not receipt:
            return {
                "ok": False,
                "error": "Транзакция не найдена в сети Base. Проверьте хэш и подождите 10–30 секунд.",
            }

        if receipt.get("status") != "0x1":
            return {
                "ok": False,
                "error": "Транзакция в сети Base завершилась с ошибкой (reverted).",
            }

        my_wallet_lower = PLATFORM_WALLET_BASE.lower().replace("0x", "").zfill(64)

        for log in receipt.get("logs", []):
            contract = (log.get("address") or "").lower()
            topics = [t.lower() for t in (log.get("topics") or [])]

            if (
                contract == USDC_BASE_CONTRACT
                and len(topics) >= 3
                and topics[0] == ERC20_TRANSFER_TOPIC
                and topics[2].endswith(my_wallet_lower)
            ):
                raw_value = int(log.get("data", "0x0"), 16)
                found_amount = round(raw_value / 1_000_000, 4)
                break
    except Exception as e:
        return {
            "ok": False,
            "error": f"Не удалось связаться с блокчейном Base: {e}. Повторите позже.",
        }

    if found_amount is None or found_amount <= 0:
        return {
            "ok": False,
            "error": "В этой транзакции не найден перевод USDC на наш кошелёк в сети Base.",
        }

    init_billing_db()
    target_key = (api_key or "").strip()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    if target_key:
        c.execute("SELECT balance_usd FROM api_keys WHERE api_key = ?", (target_key,))
        row = c.fetchone()
        if not row:
            conn.close()
            return {
                "ok": False,
                "error": (
                    "Указанный api_key не найден. Оставьте его пустым, "
                    "чтобы создать новый ключ автоматически."
                ),
            }
        new_balance = round(float(row[0]) + found_amount, 4)
        c.execute(
            "UPDATE api_keys SET balance_usd = ? WHERE api_key = ?",
            (new_balance, target_key),
        )
    else:
        target_key = "b2b_" + secrets.token_hex(16)
        new_balance = found_amount
        c.execute(
            "INSERT INTO api_keys (api_key, owner, balance_usd) VALUES (?, ?, ?)",
            (target_key, "base_usdc_auto", new_balance),
        )

    c.execute(
        "INSERT INTO used_crypto_tx (tx_hash, api_key, amount_usdt) VALUES (?, ?, ?)",
        (clean_tx, target_key, found_amount),
    )
    conn.commit()
    conn.close()

    return {
        "ok": True,
        "api_key": target_key,
        "credited_usd": found_amount,
        "balance_usd": new_balance,
        "tx_hash": clean_tx,
        "network": "Base (USDC)",
        "message": f"Успешно зачислено ${found_amount:.2f} (USDC Base). Сохраните ваш api_key!",
    }


if __name__ == "__main__":
    init_billing_db()
    print("✅ База billing.db готова.")
    print("   TRC-20 wallet:", PLATFORM_WALLET_TRC20)
    print("   Base wallet:  ", PLATFORM_WALLET_BASE or "(не задан в .env)")