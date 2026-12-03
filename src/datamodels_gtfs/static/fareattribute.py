"""fare_attributes.txt → FareAttribute (models/transit/FareAttribute in geolonia/datamodels)."""

from __future__ import annotations

import re
from collections.abc import Iterator

from ..ngsi import ordered
from ..problems import Problem
from .context import Context

TYPE = "FareAttribute"
FILE = "fare_attributes.txt"

KINDS = {
    "fareId": "Property",
    "price": "Property",
    "currencyType": "Property",
    "paymentMethod": "Property",
    "transfers": "Property",
    "agency": "Relationship",
    "transferDuration": "Property",
    "icPrice": "Property",
}

CURRENCY = re.compile(r"[A-Z]{3}")
# A price is read from its text, not through float, so a long number is never rounded.
PRICE = re.compile(r"(-?[0-9]{1,20})(?:\.([0-9]{1,20}))?")


def convert(ctx: Context) -> Iterator[dict]:
    if not ctx.feed.has(FILE):
        # GTFS-JP requires the file, but allows leaving it out when the fares are too complex for it.
        if ctx.once("no-fare-attributes"):
            ctx.problems.add(Problem(
                "file-missing", f"{FILE} is not in the feed; GTFS-JP requires it unless the fares are too "
                "complex to express",
                f"{FILE} がフィードにありません。運賃が複雑で表せない場合を除き、GTFS-JP では必須です",
                file=FILE, level="warning"))
        return
    several = ctx.feed.has("agency.txt") and sum(1 for _ in ctx.feed.rows("agency.txt")) > 1
    seen: dict[str, int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        ctx.require(row, "fare_id", "price", "currency_type", "payment_method")
        fare_id = row.get("fare_id")
        if fare_id is None or not ctx.unique(seen, fare_id, row, "fare_id"):
            continue
        # The id is urn:ngsi-ld:FareAttribute:<feedKey>:<fare_id> (notes.yaml).
        entity: dict = {"id": ctx.id(TYPE, fare_id), "type": TYPE, "fareId": fare_id}
        price = _yen(ctx, row)
        if price is not None:
            entity["price"] = price
        currency = row.get("currency_type")
        if currency is not None:
            if CURRENCY.fullmatch(currency):
                entity["currencyType"] = currency
                if currency != "JPY":
                    ctx.problem(row, "currency_type", "not-allowed",
                                f"currency_type is {currency}; GTFS-JP fares are in yen (JPY), and price is read "
                                "as a whole number", f"currency_type が {currency} です。GTFS-JP の運賃は円（JPY）で、"
                                "price は整数として読みます", level="warning")
            else:
                ctx.problem(row, "currency_type", "not-format",
                            f"{currency!r} is not a currency code of three capital letters (ISO 4217, such as JPY)",
                            f"{currency!r} は大文字 3 文字の通貨コード（ISO 4217、JPY など）ではありません")
        for attr, column, allowed, minimum in (("paymentMethod", "payment_method", (0, 1), None),
                                               ("transfers", "transfers", (0, 1, 2), None),
                                               ("transferDuration", "transfer_duration", None, 0),
                                               ("icPrice", "ic_price", None, -1)):
            value = ctx.integer(row, column, allowed=allowed, minimum=minimum)
            if value is not None:
                entity[attr] = value
        # An empty transfers means unlimited transfers: the attribute is left out (notes.yaml).
        agency = ctx.ref(row, "agency_id", "Agency", "agency.txt", "agency_id")
        if agency is not None:
            entity["agency"] = agency
        elif several:
            ctx.problem(row, "agency_id", "required-missing", "agency_id is required when the feed has several "
                        "agencies", "事業者が複数あるフィードでは agency_id が必須です")
        yield ordered(entity, KINDS)


def _yen(ctx: Context, row) -> int | None:
    """price in whole yen; a decimal such as 210.00 is accepted when it is whole."""
    text = row.get("price")
    if text is None:
        return None
    match = PRICE.fullmatch(text)
    if match is None:
        ctx.problem(row, "price", "not-number", f"{text!r} is not a number", f"{text!r} は数値ではありません")
        return None
    whole, fraction = int(match[1]), match[2]
    if fraction is not None and fraction.strip("0"):
        ctx.problem(row, "price", "not-integer", f"price {text} is not a whole number of yen",
                    f"price {text} は円単位の整数ではありません")
        return None
    if whole < 0:
        ctx.problem(row, "price", "out-of-range", f"price {text} is negative", f"price {text} が負の値です")
        return None
    return whole
