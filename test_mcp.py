import asyncio
from fastmcp import Client

API_KEY = "b2b_b4c8a16184cb797873945d036d7411c1"


async def main():
  async with Client("http://127.0.0.1:8001/mcp") as client:
    print("💰 1. Прайс-лист:")
    print((await client.call_tool("get_pricing", {})).data)

    print("\n🚫 2. Попытка вызвать платный инструмент с неверным ключом:")
    res_bad = await client.call_tool(
        "search_1688_prices",
        {"query": "наушники", "api_key": "wrong_key", "max_results": 2},
    )
    print(res_bad.data)

    print("\n✅ 3. Платный вызов с рабочим ключом (должно списаться $0.03):")
    res_ok = await client.call_tool(
        "search_1688_prices",
        {"query": "беспроводные наушники", "api_key": API_KEY, "max_results": 2},
    )
    print(res_ok.data)


asyncio.run(main())