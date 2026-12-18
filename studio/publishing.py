import json
import math
from datetime import date
from decimal import Decimal
from pathlib import Path


RULES = json.loads(Path(__file__).with_name("kdp.json").read_text(encoding="utf-8-sig"))


def royalty(currency, price, count, trim, ads=0, costs=0, sales=100, printing=None, fx=1):
    if currency not in RULES["markets"]:
        raise ValueError("Paperback marketplace unsupported. Estimate INR using a manual exchange rate.")
    if not 24 <= count <= 828 or min(price, ads, costs, sales) < 0 or fx <= 0:
        raise ValueError("Check page count and price inputs. Exchange rate must be positive.")
    cutoff, short, regular, large, fixed, regular_page, large_page = RULES["markets"][currency]
    large_trim = trim[0] > 6.12 or trim[1] > 9
    if printing is None:
        printing = (large if large_trim else regular) if count <= short else (
            fixed + count * (large_page if large_trim else regular_page))
    if printing < 0:
        raise ValueError("Printing cost cannot be negative.")
    rate = 0.6 if Decimal(str(price)) >= Decimal(str(cutoff)) else 0.5
    amount = float(Decimal(str(price)) * Decimal(str(rate)) - Decimal(str(round(printing, 2))))
    profit = amount - ads
    minimum = math.ceil(min(printing / .5 if printing / .5 < cutoff else math.inf,
                            max(cutoff, printing / .6)) * 100) / 100
    return {"currency": currency, "rate": rate, "printing": round(printing, 2),
            "royalty_per_sale": round(amount, 2), "profit_per_sale": round(profit, 2),
            "estimated_minimum_list_price": minimum,
            "break_even_sales": math.ceil(costs / profit) if profit > 0 else None,
            "sales_scenario": sales, "gross_list_price_sales": round(price * sales, 2),
            "royalty_revenue": round(amount * sales, 2),
            "scenario_profit": round(profit * sales - costs, 2),
            "converted_scenario_profit": round((profit * sales - costs) * fx, 2),
            "manual_exchange_rate": fx,
            "profit_margin_percent": round(100 * profit / price, 2) if price else None,
            "estimated": True, "eligible_price_estimate": amount >= 0,
            "verified_on": RULES["verified"], "source": RULES["sources"][2]}


def listing(book):
    theme, age = book["theme"], book["age"]
    count = sum(bool(page.get("processed")) for page in book["pages"])
    sides = (" The illustrations are printed on one side with blank reverses."
             if book["single_sided"] else "")
    return book.get("listing") or {
        "title": book["title"], "subtitle": book.get("subtitle", ""), "author": book["author"],
        "description": book.get("description") or (
            f"Explore {theme.lower()} through {count} colouring illustrations "
            f"chosen for ages {age}.{sides}"),
        "keywords": [f"{theme} colouring book", f"colouring ages {age}", f"{theme} activities",
                     f"{theme} line art", "screen free art activity",
                     f"{book.get('difficulty', 'simple')} colouring pages", "crayon and pencil activities"],
        "category_suggestions": ["Juvenile Nonfiction / Activity Books", "Games & Activities / Coloring Books"],
        "audience": book.get("audience", "Children"), "reading_age": age,
        "checklist": ["Inspect all pages and cover in KDP Print Previewer",
                      "Confirm commercial permissions for all assets",
                      "Answer KDP's AI-generated content disclosure questions during setup"]}


def verified_age_days():
    return (date.today() - date.fromisoformat(RULES["verified"])).days
