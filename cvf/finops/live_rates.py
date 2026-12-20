"""Live Cloud Offers & Rates fetcher using 100% free, zero-key public APIs.

Data sources (no API keys required):
  1. Microsoft Azure Retail Prices API: https://prices.azure.com/api/retail/prices
  2. Open Exchange Rates API (USD base): https://open.er-api.com/v6/latest/USD

Includes a 5-minute in-memory TTL cache and a clean fallback snapshot so the
dashboard stays responsive and never crashes when offline or in isolated CI tests.
"""
from datetime import datetime, timezone
import json
import time
import urllib.parse
import urllib.request

AZURE_PRICES_API = "https://prices.azure.com/api/retail/prices"
FX_API = "https://open.er-api.com/v6/latest/USD"
HOURS_PER_MONTH = 730
CACHE_TTL_SECONDS = 300

REGIONS = [
    ("eastasia", "East Asia"),
    ("eastus", "East US"),
    ("uaenorth", "UAE North"),
    ("westeurope", "West Europe"),
    ("centralindia", "Central India"),
]

CURRENCIES = {
    "USD": ("$", "US Dollar"),
    "PKR": ("Rs ", "Pakistani Rupee"),
    "EUR": ("€", "Euro"),
    "GBP": ("£", "British Pound"),
    "AED": ("AED ", "UAE Dirham"),
}

FALLBACK_FX = {"USD": 1.0, "PKR": 278.0, "EUR": 0.93, "GBP": 0.79, "AED": 3.67}

FALLBACK_ITEMS = [
    {"armSkuName": "Standard_B1s", "meterName": "B1s", "productName": "Virtual Machines BS Series", "type": "Consumption", "retailPrice": 0.0112},
    {"armSkuName": "Standard_B2s", "meterName": "B2s", "productName": "Virtual Machines BS Series", "type": "Consumption", "retailPrice": 0.0448},
    {"armSkuName": "Standard_B2s", "meterName": "B2s Spot", "productName": "Virtual Machines BS Series", "type": "Consumption", "retailPrice": 0.0135},
    {"armSkuName": "Standard_D2s_v5", "meterName": "D2s v5", "productName": "Virtual Machines Dsv5 Series", "type": "Consumption", "retailPrice": 0.1040},
    {"armSkuName": "Standard_D2s_v5", "meterName": "D2s v5 Spot", "productName": "Virtual Machines Dsv5 Series", "type": "Consumption", "retailPrice": 0.0290},
    {"armSkuName": "Standard_D4s_v5", "meterName": "D4s v5", "productName": "Virtual Machines Dsv5 Series", "type": "Consumption", "retailPrice": 0.2080},
    {"armSkuName": "Standard_D4s_v5", "meterName": "D4s v5 Spot", "productName": "Virtual Machines Dsv5 Series", "type": "Consumption", "retailPrice": 0.0580},
    {"armSkuName": "Standard_E2s_v5", "meterName": "E2s v5", "productName": "Virtual Machines Esv5 Series", "type": "Consumption", "retailPrice": 0.1380},
]

_CACHE = {}
_METRICS = {"live_fetches": 0}


def clear_cache():
    _CACHE.clear()


def live_fetch_count() -> int:
    return _METRICS["live_fetches"]


def _http_get_json(url: str, timeout: float = 8.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "ChainVault-FinOps/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _classify_offer(item: dict) -> str:
    meter = (item.get("meterName") or "").lower()
    ptype = (item.get("type") or "").lower()
    if "spot" in meter:
        return "Spot Deal"
    if "low priority" in meter:
        return "Low Priority"
    if ptype == "reservation":
        return "Reserved Offer"
    return "Pay-As-You-Go"


def _select_offers(raw_items: list, region: str, fx_rate: float, currency: str, limit: int = 16) -> list:
    """Filter valid Linux/general VM hourly offers and sort cleanly by monthly rate."""
    seen = set()
    rows = []
    for item in raw_items:
        price = float(item.get("retailPrice") or 0)
        sku = (item.get("armSkuName") or "").strip()
        meter = (item.get("meterName") or "").strip()
        product = (item.get("productName") or "").strip()
        unit = (item.get("unitOfMeasure") or "1 Hour").lower()
        if price <= 0 or not sku or "windows" in product.lower() or "hour" not in unit:
            continue
        offer_type = _classify_offer(item)
        key = (sku, offer_type)
        if key in seen:
            continue
        seen.add(key)
        monthly_usd = round(price * HOURS_PER_MONTH, 2)
        rows.append({
            "sku": sku,
            "product": product.replace("Virtual Machines ", ""),
            "meter": meter,
            "region": region,
            "offerType": offer_type,
            "hourlyUsd": round(price, 4),
            "monthlyUsd": monthly_usd,
            "hourlyLocal": round(price * fx_rate, 2),
            "monthlyLocal": round(monthly_usd * fx_rate, 2),
            "currency": currency,
        })

    # Prioritize showing a balanced mix of Pay-As-You-Go and Spot Deals, cheapest first
    spot = sorted([r for r in rows if r["offerType"] == "Spot Deal"], key=lambda r: r["monthlyUsd"])
    payg = sorted([r for r in rows if r["offerType"] == "Pay-As-You-Go"], key=lambda r: r["monthlyUsd"])
    other = sorted([r for r in rows if r["offerType"] not in ("Spot Deal", "Pay-As-You-Go")], key=lambda r: r["monthlyUsd"])

    picked = payg[: limit // 2] + spot[: limit // 2]
    if len(picked) < limit:
        picked += (payg[limit // 2:] + spot[limit // 2:] + other)[: limit - len(picked)]
    return sorted(picked, key=lambda r: r["monthlyUsd"])


def get_live_cloud_rates(region: str = "eastasia", currency: str = "USD",
                         force_refresh: bool = False, fetcher=None) -> dict:
    """Return live Azure cloud VM offers & exchange rates (cached 5 min, safe fallback)."""
    valid_regions = {r[0] for r in REGIONS}
    region = region if region in valid_regions else "eastasia"
    currency = currency.upper() if currency.upper() in CURRENCIES else "USD"
    symbol, currency_name = CURRENCIES[currency]

    cache_key = (region, currency)
    now = time.time()
    if not force_refresh and cache_key in _CACHE and (now - _CACHE[cache_key]["_ts"] < CACHE_TTL_SECONDS):
        return _CACHE[cache_key]

    fetch = fetcher or _http_get_json
    live_prices = False
    live_fx = False
    errors = []

    # 1. Live Exchange Rate (USD -> selected currency)
    fx_rate = FALLBACK_FX[currency]
    if currency == "USD":
        fx_rate = 1.0
        live_fx = True
    else:
        try:
            fx_data = fetch(FX_API)
            rates = fx_data.get("rates") or {}
            if currency in rates:
                fx_rate = float(rates[currency])
                live_fx = True
        except Exception as exc:
            errors.append(f"FX API fallback: {exc}")

    # 2. Live Azure Retail Prices API (Virtual Machines in selected region)
    odata_filter = f"serviceName eq 'Virtual Machines' and armRegionName eq '{region}' and priceType eq 'Consumption'"
    azure_url = f"{AZURE_PRICES_API}?$filter={urllib.parse.quote(odata_filter)}"
    raw_items = FALLBACK_ITEMS
    try:
        az_data = fetch(azure_url)
        items = az_data.get("Items") or []
        if items:
            raw_items = items
            live_prices = True
            _METRICS["live_fetches"] += 1
    except Exception as exc:
        errors.append(f"Azure Prices API fallback: {exc}")

    offers = _select_offers(raw_items, region, fx_rate, currency)
    payg_offers = [o for o in offers if o["offerType"] == "Pay-As-You-Go"]
    spot_offers = [o for o in offers if o["offerType"] == "Spot Deal"]

    cheapest_payg = payg_offers[0] if payg_offers else (offers[0] if offers else None)
    cheapest_spot = spot_offers[0] if spot_offers else None

    spot_discount_pct = 0
    if cheapest_payg and cheapest_spot and cheapest_payg["monthlyUsd"] > 0:
        spot_discount_pct = max(0, round((1.0 - (cheapest_spot["monthlyUsd"] / cheapest_payg["monthlyUsd"])) * 100))

    result = {
        "_ts": now,
        "sourceStatus": "LIVE API" if live_prices else "FALLBACK SNAPSHOT",
        "isLive": live_prices,
        "fxIsLive": live_fx,
        "fetchedAt": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "region": region,
        "regionLabel": dict(REGIONS).get(region, region),
        "currency": currency,
        "currencySymbol": symbol,
        "currencyName": currency_name,
        "fxRate": round(fx_rate, 4),
        "offersCount": len(offers),
        "offers": offers,
        "cheapestPayg": cheapest_payg,
        "cheapestSpot": cheapest_spot,
        "spotDiscountPct": spot_discount_pct,
        "apis": {
            "azurePrices": AZURE_PRICES_API,
            "exchangeRates": FX_API,
        },
        "notes": errors,
    }
    _CACHE[cache_key] = result
    return result
