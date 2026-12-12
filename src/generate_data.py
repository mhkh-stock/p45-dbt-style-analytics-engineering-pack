#!/usr/bin/env python3
"""Generate the SAMPLE raw source CSVs (seed 45, deterministic).

Mehran Fresh Foods, Hyderabad is a fictional business. The files mimic
what a client's operational system would land in a raw schema: orders,
order items, customers, products, payments -- each row stamped with
_loaded_at so source freshness can be checked. A second orders file
(orders_batch2_SAMPLE.csv) simulates the next incremental load: new
orders for 23-29 Nov 2026 plus one late correction to an older order.

Planted defects (documented in data/README.md, found by the tests):
  * 2 orders on channel 'whatsapp' (not in accepted_values)
  * 5 orders with discount_pct above the 30% policy cap
  * 3 completed orders with no payment row
  * stale _loaded_at on customers (warn) and products (error)

NOT run on a real client: there, the client's own raw tables replace
these CSVs and everything downstream is unchanged.
"""
import csv
import math
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SEED = 45
START = date(2026, 9, 1)
CUTOFF = date(2026, 11, 22)          # initial load ends here
END = date(2026, 11, 29)             # batch 2 ends here
REFERENCE_NOW = "2026-11-30 08:00:00"  # freshness is judged at this time

CITIES = ["Hyderabad", "Karachi", "Sukkur", "Larkana", "Mirpurkhas",
          "Nawabshah", "Khairpur", "Dadu"]
SEGMENTS = ["retail", "wholesale", "online"]
CATEGORIES = {
    "Dairy": ["Fresh Milk 1L", "Yogurt 500g", "Desi Ghee 1kg", "Paneer 250g",
              "Butter 200g", "Cheese Slices 10pc"],
    "Bakery": ["Whole Wheat Bread", "Bun Pack 6pc", "Cake Rusk 400g",
               "Croissant 4pc", "Biscuits Family Pack", "Puff Pastry 500g"],
    "Meat & Poultry": ["Chicken Whole 1kg", "Beef Mince 500g",
                       "Mutton Chops 500g", "Chicken Breast 500g",
                       "Fish Rohu 1kg", "Eggs Dozen"],
    "Produce": ["Tomatoes 1kg", "Onions 1kg", "Potatoes 1kg",
                "Green Chillies 250g", "Lemons 500g", "Bananas Dozen"],
    "Pantry": ["Basmati Rice 5kg", "Atta 10kg", "Cooking Oil 5L",
               "Sugar 1kg", "Daal Chana 1kg", "Tea Leaves 950g"],
    "Frozen": ["Frozen Paratha 5pc", "Chicken Nuggets 500g",
               "Frozen Peas 500g", "Ice Cream 1.5L", "Frozen Fries 1kg",
               "Seekh Kebab 12pc"],
}
CHANNELS = ["store", "store", "store", "web", "app", "phone"]
STATUSES = (["completed"] * 86 + ["cancelled"] * 6 + ["refunded"] * 3
            + ["pending"] * 5)
METHODS = ["cash", "card", "bank_transfer", "mobile_wallet"]


def write_csv(name, rows, fields):
    with open(RAW / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote data/raw/{name} ({len(rows)} rows)")


def main():
    rng = random.Random(SEED)
    RAW.mkdir(parents=True, exist_ok=True)

    customers = [{
        "customer_id": 1001 + i,
        "customer_name": f"SAMPLE Customer {i + 1:03d}",
        "city": rng.choice(CITIES),
        "segment": rng.choice(SEGMENTS),
        "signed_up_on": (START - timedelta(days=rng.randint(10, 700))).isoformat(),
        "_loaded_at": "2026-11-28 02:00:00",   # 54h old at reference -> WARN
    } for i in range(120)]

    products, pid = [], 2001
    for cat, names in CATEGORIES.items():
        for name in names:
            cost = rng.randint(90, 4200)
            products.append({
                "product_id": pid, "product_name": name, "category": cat,
                "unit_cost_pkr": cost,
                "list_price_pkr": round(cost * rng.uniform(1.15, 1.45)),
                "_loaded_at": "2026-11-25 08:00:00",  # 120h old -> ERROR
            })
            pid += 1

    orders, items, payments = [], [], []
    item_id, payment_id = 500001, 900001

    def make_order(oid, day, loaded_at):
        nonlocal item_id, payment_id
        status = rng.choice(STATUSES)
        channel = rng.choice(CHANNELS)
        discount = rng.choice([0, 0, 0, 5, 5, 10, 10, 15, 20])
        order = {
            "order_id": oid,
            "customer_id": rng.choice(customers)["customer_id"],
            "order_date": day.isoformat(),
            "status": status,
            "channel": channel,
            "discount_pct": discount,
            "updated_at": f"{day.isoformat()} {rng.randint(9, 21):02d}:"
                          f"{rng.randint(0, 59):02d}:00",
            "_loaded_at": loaded_at,
        }
        gross = 0
        for _ in range(rng.randint(1, 5)):
            p = rng.choice(products)
            qty = rng.randint(1, 12)
            price = p["list_price_pkr"]
            items.append({
                "item_id": item_id, "order_id": oid,
                "product_id": p["product_id"], "qty": qty,
                "unit_price_pkr": price,
                "_loaded_at": "2026-11-29 20:00:00",
            })
            item_id += 1
            gross += qty * price
        net = math.floor(gross * (100 - discount) / 100 + 0.5)  # half-up, like SQL ROUND
        if status in ("completed", "refunded"):
            payments.append({
                "payment_id": payment_id, "order_id": oid,
                "method": rng.choice(METHODS), "amount_pkr": net,
                "paid_at": f"{day.isoformat()} 18:30:00",
                "_loaded_at": "2026-11-29 18:00:00",
            })
            payment_id += 1
        return order

    oid = 700001
    day = START
    while day <= CUTOFF:
        for _ in range(rng.randint(8, 14)):
            orders.append(make_order(oid, day, "2026-11-22 20:00:00"))
            oid += 1
        day += timedelta(days=1)
    initial_orders = list(orders)
    initial_items = list(items)
    initial_payments = list(payments)

    # --- planted defects in the initial load ---------------------------
    completed = [o for o in initial_orders if o["status"] == "completed"]
    for o in completed[:2]:
        o["channel"] = "whatsapp"                    # accepted_values FAIL
    for o in completed[2:7]:
        o["discount_pct"] = rng.choice([35, 40, 45])  # singular WARN
        # keep its payment consistent with the new discount
        gross = sum(i["qty"] * i["unit_price_pkr"] for i in initial_items
                    if i["order_id"] == o["order_id"])
        for p in initial_payments:
            if p["order_id"] == o["order_id"]:
                p["amount_pkr"] = math.floor(gross * (100 - o["discount_pct"]) / 100 + 0.5)
    unpaid_ids = {o["order_id"] for o in completed[7:10]}
    initial_payments = [p for p in initial_payments
                        if p["order_id"] not in unpaid_ids]  # singular WARN

    # --- batch 2: the next incremental load ----------------------------
    batch2 = []
    day = CUTOFF + timedelta(days=1)
    while day <= END:
        for _ in range(rng.randint(9, 13)):
            batch2.append(make_order(oid, day, "2026-11-29 20:00:00"))
            oid += 1
        day += timedelta(days=1)
    batch2_items = items[len(initial_items):]
    batch2_payments = payments[len(initial_payments) + len(unpaid_ids):]
    # payments list still contains the 3 removed rows; rebuild cleanly:
    batch2_ids = {o["order_id"] for o in batch2}
    batch2_payments = [p for p in payments if p["order_id"] in batch2_ids]

    # one late correction: an older pending order completes in batch 2
    pending = next(o for o in initial_orders if o["status"] == "pending")
    correction = dict(pending)
    correction.update(status="completed",
                      updated_at="2026-11-27 10:15:00",
                      _loaded_at="2026-11-29 20:00:00")
    gross = sum(i["qty"] * i["unit_price_pkr"] for i in initial_items
                if i["order_id"] == pending["order_id"])
    batch2.append(correction)
    batch2_payments.append({
        "payment_id": payment_id, "order_id": pending["order_id"],
        "method": "bank_transfer",
        "amount_pkr": math.floor(gross * (100 - pending["discount_pct"]) / 100 + 0.5),
        "paid_at": "2026-11-27 10:20:00",
        "_loaded_at": "2026-11-29 18:00:00",
    })

    write_csv("customers_SAMPLE.csv", customers,
              ["customer_id", "customer_name", "city", "segment",
               "signed_up_on", "_loaded_at"])
    write_csv("products_SAMPLE.csv", products,
              ["product_id", "product_name", "category", "unit_cost_pkr",
               "list_price_pkr", "_loaded_at"])
    write_csv("orders_SAMPLE.csv", initial_orders,
              ["order_id", "customer_id", "order_date", "status", "channel",
               "discount_pct", "updated_at", "_loaded_at"])
    write_csv("orders_batch2_SAMPLE.csv", batch2,
              ["order_id", "customer_id", "order_date", "status", "channel",
               "discount_pct", "updated_at", "_loaded_at"])
    write_csv("order_items_SAMPLE.csv", initial_items,
              ["item_id", "order_id", "product_id", "qty", "unit_price_pkr",
               "_loaded_at"])
    write_csv("order_items_batch2_SAMPLE.csv", batch2_items,
              ["item_id", "order_id", "product_id", "qty", "unit_price_pkr",
               "_loaded_at"])
    write_csv("payments_SAMPLE.csv", initial_payments,
              ["payment_id", "order_id", "method", "amount_pkr", "paid_at",
               "_loaded_at"])
    write_csv("payments_batch2_SAMPLE.csv", batch2_payments,
              ["payment_id", "order_id", "method", "amount_pkr", "paid_at",
               "_loaded_at"])

    manifest = {
        "business": "Mehran Fresh Foods, Hyderabad (fictional, SAMPLE)",
        "seed": SEED,
        "period": f"{START} to {END}",
        "initial_load_through": str(CUTOFF),
        "reference_now": REFERENCE_NOW,
        "rows": {
            "customers": len(customers), "products": len(products),
            "orders_initial": len(initial_orders),
            "orders_batch2": len(batch2),
            "order_items": len(initial_items) + len(batch2_items),
            "payments": len(initial_payments) + len(batch2_payments),
        },
        "planted_defects": [
            "2 orders channel='whatsapp' (accepted_values should FAIL)",
            "5 orders discount_pct 35-45 (singular policy test should WARN)",
            "3 completed orders with no payment (singular test should WARN)",
            "customers _loaded_at 54h old (freshness WARN), "
            "products 120h old (freshness ERROR)",
            "batch2 carries 1 late correction (pending -> completed)",
        ],
    }
    (RAW / "data_manifest.json").write_text(json.dumps(manifest, indent=2))
    print("wrote data/raw/data_manifest.json")


if __name__ == "__main__":
    main()
