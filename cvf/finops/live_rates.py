"""Live Multi-Cloud Offers & Rates fetcher using 100% free, zero-key public APIs.

Data sources (no API keys required):
  1. Microsoft Azure Retail Prices API (paginated): https://prices.azure.com/api/retail/prices
  2. Open Exchange Rates API (USD base): https://open.er-api.com/v6/latest/USD
  3. Curated Multi-Cloud Benchmark Catalog (AWS EC2/S3/RDS/Lambda, GCP Compute/SQL/Storage,
     Oracle Cloud OCI, and DigitalOcean) converted live via real-time FX rates.

Includes a 5-minute in-memory TTL cache, full-text search (e.g. EC2, S3, B2s, Spot, RDS, GPU),
provider & category filters, and pagination.
"""
from datetime import datetime, timezone
import json
import math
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

PROVIDERS = [
    ("ALL", "All Providers"),
    ("Azure", "Microsoft Azure"),
    ("AWS", "Amazon AWS"),
    ("GCP", "Google Cloud (GCP)"),
    ("Oracle", "Oracle Cloud (OCI)"),
    ("DigitalOcean", "DigitalOcean"),
]

CATEGORIES = [
    ("ALL", "All Services"),
    ("Compute", "Compute / VMs (EC2, Azure VM, GCE)"),
    ("Spot", "Spot / Preemptible Deals"),
    ("Storage", "Storage (S3, EBS, Blob)"),
    ("Database", "Databases (RDS, SQL, MongoDB)"),
    ("Networking", "Networking & Serverless"),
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

# Multi-cloud benchmark rates (AWS, GCP, Oracle Cloud, DigitalOcean + Azure non-VM services)
# All hourlyUsd values are converted live using real-time Open Exchange Rates FX.
MULTI_CLOUD_BENCHMARKS = [
    # --- Amazon AWS (EC2, Spot, S3, EBS, RDS, DynamoDB, Lambda, CloudFront) ---
    ("AWS", "EC2", "Compute", "t3.micro", "AWS EC2 Burstable 2 vCPU / 1 GiB", "Pay-As-You-Go", 0.0104),
    ("AWS", "EC2", "Compute", "t3.small", "AWS EC2 Burstable 2 vCPU / 2 GiB", "Pay-As-You-Go", 0.0208),
    ("AWS", "EC2", "Compute", "t3.medium", "AWS EC2 Burstable 2 vCPU / 4 GiB", "Pay-As-You-Go", 0.0416),
    ("AWS", "EC2", "Compute", "t3.medium-spot", "AWS EC2 t3.medium Spot Instance", "Spot Deal", 0.0125),
    ("AWS", "EC2", "Compute", "m6i.large", "AWS EC2 General Purpose 2 vCPU / 8 GiB", "Pay-As-You-Go", 0.0960),
    ("AWS", "EC2", "Compute", "m6i.large-spot", "AWS EC2 m6i.large Spot Instance", "Spot Deal", 0.0310),
    ("AWS", "EC2", "Compute", "c6g.xlarge", "AWS EC2 Graviton2 Compute 4 vCPU / 8 GiB", "Pay-As-You-Go", 0.1360),
    ("AWS", "EC2", "Compute", "c6g.xlarge-spot", "AWS EC2 c6g.xlarge Spot Instance", "Spot Deal", 0.0435),
    ("AWS", "EC2", "Compute", "r6i.large", "AWS EC2 Memory Optimized 2 vCPU / 16 GiB", "Pay-As-You-Go", 0.1260),
    ("AWS", "EC2 GPU", "Compute", "g4dn.xlarge", "AWS EC2 NVIDIA T4 GPU 4 vCPU / 16 GiB", "Pay-As-You-Go", 0.5260),
    ("AWS", "EC2 GPU", "Compute", "g4dn.xlarge-spot", "AWS EC2 NVIDIA T4 GPU Spot Instance", "Spot Deal", 0.1680),
    ("AWS", "S3", "Storage", "S3-Standard-1TB", "AWS S3 Standard Object Storage (1 TB/mo)", "Pay-As-You-Go", 0.0315),
    ("AWS", "S3", "Storage", "S3-Glacier-1TB", "AWS S3 Glacier Instant Retrieval (1 TB/mo)", "Reserved Offer", 0.0055),
    ("AWS", "EBS", "Storage", "EBS-gp3-500GB", "AWS EBS gp3 SSD Block Volume (500 GB/mo)", "Pay-As-You-Go", 0.0548),
    ("AWS", "RDS", "Database", "db.t3.medium", "AWS RDS MySQL / PostgreSQL 2 vCPU / 4 GiB", "Pay-As-You-Go", 0.0680),
    ("AWS", "RDS", "Database", "db.m6i.large", "AWS RDS Production PostgreSQL 2 vCPU / 8 GiB", "Pay-As-You-Go", 0.1710),
    ("AWS", "DynamoDB", "Database", "DynamoDB-10M", "AWS DynamoDB Serverless NoSQL (10M ops/mo)", "Pay-As-You-Go", 0.0171),
    ("AWS", "Lambda", "Networking", "Lambda-10M-Req", "AWS Lambda Serverless Compute (10M invokes)", "Pay-As-You-Go", 0.0247),
    ("AWS", "CloudFront", "Networking", "CloudFront-1TB", "AWS CloudFront Global CDN Egress (1 TB/mo)", "Pay-As-You-Go", 0.1164),

    # --- Google Cloud (GCP) ---
    ("GCP", "Compute Engine", "Compute", "e2-micro", "GCP Compute Engine 2 vCPU / 1 GiB", "Pay-As-You-Go", 0.0084),
    ("GCP", "Compute Engine", "Compute", "e2-standard-2", "GCP Compute Engine 2 vCPU / 8 GiB", "Pay-As-You-Go", 0.0670),
    ("GCP", "Compute Engine", "Compute", "e2-standard-2-spot", "GCP Compute Engine e2-standard-2 Spot VM", "Spot Deal", 0.0201),
    ("GCP", "Compute Engine", "Compute", "n2-standard-4", "GCP Compute Engine 4 vCPU / 16 GiB", "Pay-As-You-Go", 0.1942),
    ("GCP", "Compute Engine", "Compute", "n2-standard-4-spot", "GCP Compute Engine n2-standard-4 Spot VM", "Spot Deal", 0.0486),
    ("GCP", "Compute Engine", "Compute", "c3-standard-4", "GCP High-Performance Compute 4 vCPU / 16 GiB", "Pay-As-You-Go", 0.2088),
    ("GCP", "Cloud Storage", "Storage", "GCS-Standard-1TB", "GCP Cloud Storage Multi-Region (1 TB/mo)", "Pay-As-You-Go", 0.0274),
    ("GCP", "Persistent Disk", "Storage", "PD-SSD-500GB", "GCP Balanced SSD Persistent Disk (500 GB/mo)", "Pay-As-You-Go", 0.0685),
    ("GCP", "Cloud SQL", "Database", "db-custom-2-8192", "GCP Cloud SQL PostgreSQL 2 vCPU / 8 GiB", "Pay-As-You-Go", 0.1230),
    ("GCP", "BigQuery", "Database", "BQ-OnDemand-5TB", "GCP BigQuery Analytics Queries (5 TB/mo)", "Pay-As-You-Go", 0.0428),
    ("GCP", "Cloud Run", "Networking", "CloudRun-2M-Req", "GCP Cloud Run Serverless Containers", "Pay-As-You-Go", 0.0192),
    ("GCP", "GKE", "Networking", "GKE-Autopilot-2vCPU", "GCP Managed Kubernetes Autopilot Pod", "Pay-As-You-Go", 0.0890),

    # --- Oracle Cloud (OCI) ---
    ("Oracle", "OCI Compute", "Compute", "VM.Standard.A1.Flex", "OCI Ampere ARM 4 OCPU / 24 GiB", "Pay-As-You-Go", 0.0400),
    ("Oracle", "OCI Compute", "Compute", "VM.Standard.E4.Flex", "OCI AMD EPYC 2 OCPU / 16 GiB", "Pay-As-You-Go", 0.0740),
    ("Oracle", "OCI Compute", "Compute", "VM.Standard.E4-Preempt", "OCI Preemptible AMD EPYC 2 OCPU / 16 GiB", "Spot Deal", 0.0370),
    ("Oracle", "OCI Storage", "Storage", "OCI-Object-1TB", "OCI Standard Object Storage (1 TB/mo)", "Pay-As-You-Go", 0.0349),
    ("Oracle", "Autonomous DB", "Database", "ADB-Serverless-1OCPU", "OCI Autonomous Database Serverless", "Pay-As-You-Go", 0.3200),
    ("Oracle", "OCI Network", "Networking", "OCI-LB-100Mbps", "OCI Flexible Load Balancer (100 Mbps)", "Pay-As-You-Go", 0.0115),

    # --- DigitalOcean ---
    ("DigitalOcean", "Droplets", "Compute", "s-2vcpu-4gb", "DigitalOcean Basic Droplet 2 vCPU / 4 GiB", "Pay-As-You-Go", 0.0357),
    ("DigitalOcean", "Droplets", "Compute", "g-4vcpu-16gb", "DigitalOcean General Purpose 4 vCPU / 16 GiB", "Pay-As-You-Go", 0.1875),
    ("DigitalOcean", "Droplets", "Compute", "c-4-8gb", "DigitalOcean CPU-Optimized 4 vCPU / 8 GiB", "Pay-As-You-Go", 0.1250),
    ("DigitalOcean", "Spaces", "Storage", "DO-Spaces-1TB", "DigitalOcean Spaces S3-Compatible (1 TB/mo)", "Pay-As-You-Go", 0.0274),
    ("DigitalOcean", "Managed DB", "Database", "DO-MongoDB-2vCPU", "DigitalOcean Managed MongoDB Replica", "Pay-As-You-Go", 0.0890),
    ("DigitalOcean", "App Platform", "Networking", "DO-App-Pro", "DigitalOcean Managed PaaS Container", "Pay-As-You-Go", 0.0178),

    # --- Additional Azure Non-VM Services (Storage, Cosmos DB, App Service, Front Door) ---
    ("Azure", "Blob Storage", "Storage", "Azure-Blob-Hot-1TB", "Azure Blob Storage Hot LRS (1 TB/mo)", "Pay-As-You-Go", 0.0285),
    ("Azure", "Managed Disk", "Storage", "Premium-SSD-P20", "Azure Premium SSD 512 GiB Managed Disk", "Pay-As-You-Go", 0.1052),
    ("Azure", "Cosmos DB", "Database", "Cosmos-Mongo-400RU", "Azure Cosmos DB for MongoDB (400 RU/s)", "Pay-As-You-Go", 0.0320),
    ("Azure", "Azure SQL", "Database", "SQL-GP-2vCore", "Azure SQL Database General Purpose 2 vCore", "Pay-As-You-Go", 0.5040),
    ("Azure", "App Service", "Networking", "AppService-Linux-B1", "Azure App Service Linux Container Basic B1", "Pay-As-You-Go", 0.0180),
    ("Azure", "App Service", "Networking", "AppService-Linux-F1", "Azure App Service Linux Free Tier (Student)", "Reserved Offer", 0.0001),
]

_CACHE = {}
_METRICS = {"live_fetches": 0}


def clear_cache():
    _CACHE.clear()


def live_fetch_count() -> int:
    return _METRICS["live_fetches"]


def _http_get_json(url: str, timeout: float = 8.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "ChainVault-FinOps/2.0"})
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


def _select_azure_offers(raw_items: list, region: str, fx_rate: float, currency: str, limit: int = 80) -> list:
    """Extract a rich variety of valid Linux/general Azure VM hourly offers."""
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
            "provider": "Azure",
            "service": "Azure VM",
            "category": "Compute",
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
            "source": "Live Azure API",
        })

    spot = sorted([r for r in rows if r["offerType"] == "Spot Deal"], key=lambda r: r["monthlyUsd"])
    payg = sorted([r for r in rows if r["offerType"] == "Pay-As-You-Go"], key=lambda r: r["monthlyUsd"])
    other = sorted([r for r in rows if r["offerType"] not in ("Spot Deal", "Pay-As-You-Go")], key=lambda r: r["monthlyUsd"])

    half = limit // 2
    picked = payg[:half] + spot[:half]
    if len(picked) < limit:
        picked += (payg[half:] + spot[half:] + other)[: limit - len(picked)]
    return sorted(picked, key=lambda r: r["monthlyUsd"])


def _build_benchmark_offers(region: str, fx_rate: float, currency: str) -> list:
    out = []
    for provider, service, category, sku, product, offer_type, hourly in MULTI_CLOUD_BENCHMARKS:
        monthly_usd = round(hourly * HOURS_PER_MONTH, 2)
        out.append({
            "provider": provider,
            "service": service,
            "category": category,
            "sku": sku,
            "product": product,
            "meter": f"{service} {sku}",
            "region": region,
            "offerType": offer_type,
            "hourlyUsd": round(hourly, 4),
            "monthlyUsd": monthly_usd,
            "hourlyLocal": round(hourly * fx_rate, 2),
            "monthlyLocal": round(monthly_usd * fx_rate, 2),
            "currency": currency,
            "source": "Multi-Cloud Benchmark",
        })
    return out


def query_offers(offers: list, provider: str = "ALL", category: str = "ALL",
                 q: str = "", page: int = 1, per_page: int = 15) -> dict:
    """Filter, full-text search (EC2, S3, B2s, Spot, RDS, GPU, etc.), and paginate offers."""
    provider = (provider or "ALL").strip()
    category = (category or "ALL").strip()
    q_clean = (q or "").strip()
    q_lower = q_clean.lower()

    # Count per provider (before provider filter, respecting search/category)
    provider_counts = {"ALL": len(offers)}
    for o in offers:
        p = o.get("provider", "Azure")
        provider_counts[p] = provider_counts.get(p, 0) + 1

    filtered = []
    for o in offers:
        if provider and provider != "ALL" and o.get("provider", "").lower() != provider.lower():
            continue
        if category and category != "ALL":
            if category == "Spot":
                if "spot" not in o.get("offerType", "").lower():
                    continue
            elif o.get("category", "").lower() != category.lower():
                continue
        if q_lower:
            haystack = " ".join([
                str(o.get("provider", "")),
                str(o.get("service", "")),
                str(o.get("category", "")),
                str(o.get("sku", "")),
                str(o.get("product", "")),
                str(o.get("meter", "")),
                str(o.get("offerType", "")),
                str(o.get("region", "")),
            ]).lower()
            tokens = [tok for tok in q_lower.split() if tok]
            if not all(tok in haystack for tok in tokens):
                continue
        filtered.append(o)

    per_page = per_page if per_page in (10, 15, 25, 50) else 15
    total = len(filtered)
    total_pages = max(1, math.ceil(total / per_page))
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    end = min(start + per_page, total)

    return {
        "items": filtered[start:end],
        "total": total,
        "page": page,
        "perPage": per_page,
        "totalPages": total_pages,
        "hasPrev": page > 1,
        "hasNext": page < total_pages,
        "startIdx": start + 1 if total else 0,
        "endIdx": end,
        "provider": provider,
        "category": category,
        "q": q_clean,
        "providerCounts": provider_counts,
    }


def get_live_cloud_rates(region: str = "eastasia", currency: str = "USD",
                         force_refresh: bool = False, fetcher=None) -> dict:
    """Return live Azure Retail API + multi-cloud (AWS, GCP, Oracle, DigitalOcean) offers."""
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

    # 2. Live Azure Retail Prices API (fetch up to 2 pages for wide SKU variety!)
    odata_filter = f"serviceName eq 'Virtual Machines' and armRegionName eq '{region}' and priceType eq 'Consumption'"
    azure_url = f"{AZURE_PRICES_API}?$filter={urllib.parse.quote(odata_filter)}"
    raw_items = []
    try:
        az_data = fetch(azure_url)
        items = az_data.get("Items") or []
        if items:
            raw_items.extend(items)
            live_prices = True
            _METRICS["live_fetches"] += 1
            next_link = az_data.get("NextPageLink")
            if next_link and fetcher is None:
                try:
                    page2 = fetch(next_link)
                    raw_items.extend(page2.get("Items") or [])
                except Exception:
                    pass
    except Exception as exc:
        errors.append(f"Azure Prices API fallback: {exc}")

    if not raw_items:
        raw_items = FALLBACK_ITEMS

    azure_offers = _select_azure_offers(raw_items, region, fx_rate, currency, limit=80)
    benchmark_offers = _build_benchmark_offers(region, fx_rate, currency)
    all_offers = sorted(azure_offers + benchmark_offers, key=lambda r: r["monthlyUsd"])

    # Compute headline KPIs from Azure/Compute offers
    compute_payg = [o for o in azure_offers if o["offerType"] == "Pay-As-You-Go"]
    compute_spot = [o for o in azure_offers if o["offerType"] == "Spot Deal"]
    cheapest_payg = compute_payg[0] if compute_payg else (azure_offers[0] if azure_offers else None)
    cheapest_spot = compute_spot[0] if compute_spot else None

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
        "offersCount": len(all_offers),
        "azureLiveCount": len(azure_offers),
        "offers": all_offers,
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
