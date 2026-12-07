"""The Egyptian Tax Authority's e-invoice, version 1.0 (https://sdk.invoicing.eta.gov.eg/documents/invoice-v1-0/): the
document as data, without the signature, which the accredited provider adds.

The authority recalculates every figure from quantity, price and rate, with five decimals. A line whose own total was
rounded differently is therefore sent as one item at its agreed price.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

STEP = Decimal("0.00001")
UNITS = {"hour": "HUR", "day": "DAY", "month": "MON"}
STANDARD_VAT_BP = 1400


@dataclass(frozen=True)
class Address:
    country: str
    governorate: str
    city: str
    street: str
    building: str


@dataclass(frozen=True)
class Party:
    kind: str  # B: business in Egypt, P: person, F: foreigner
    tax_id: str
    name: str
    address: Address
    branch: str = ""  # the issuer's


@dataclass(frozen=True)
class Item:
    description: str
    unit: str
    quantity: Decimal
    price: Decimal  # of one unit, in the invoice's currency
    net: Decimal
    tax_bp: int


def _five(value: Decimal) -> Decimal:
    return value.quantize(STEP, rounding=ROUND_HALF_UP)


def digits(tax_id: str) -> str:
    """Registration numbers are written with dashes or spaces ("123-456-789") and sent without."""
    return "".join(c for c in tax_id if c.isalnum())


def _party(party: Party) -> dict[str, Any]:
    a = party.address
    address = {"country": a.country, "governate": a.governorate, "regionCity": a.city, "street": a.street,
               "buildingNumber": a.building}  # fmt: skip
    if party.branch:
        address["branchID"] = party.branch
    return {"type": party.kind, "id": digits(party.tax_id), "name": party.name, "address": address}


def _vat_type(tax_bp: int, buyer: Party) -> str:
    if tax_bp:
        return "V009" if tax_bp == STANDARD_VAT_BP else "V010"
    return "V001" if buyer.kind == "F" else "V003"  # export, or exempt


def _line(item: Item, code: str, buyer: Party, currency: str, rate: Decimal) -> tuple[dict[str, Any], Decimal, Decimal]:
    quantity, price, unit = item.quantity, item.price, UNITS.get(item.unit, "EA")
    if price != _five(price) or quantity * price != item.net:
        quantity, price, unit = Decimal(1), item.net, "EA"
    egp = _five(price * rate)
    sales = _five(quantity * egp)
    tax = _five(sales * item.tax_bp / 10_000)
    value: dict[str, Any] = {"currencySold": currency, "amountEGP": float(egp)}
    if currency != "EGP":
        value |= {"amountSold": float(price), "currencyExchangeRate": float(_five(rate))}
    line = {
        "description": item.description, "itemType": "EGS", "itemCode": code, "unitType": unit,
        "quantity": float(quantity), "unitValue": value, "salesTotal": float(sales), "total": float(sales + tax),
        "valueDifference": 0, "totalTaxableFees": 0, "netTotal": float(sales), "itemsDiscount": 0,
        "taxableItems": [{"taxType": "T1", "amount": float(tax), "subType": _vat_type(item.tax_bp, buyer),
                          "rate": item.tax_bp / 100}],
    }  # fmt: skip
    return line, sales, tax


def build(
    *, kind: Literal["i", "c"], number: str, issued_at: datetime, activity: str, item_code: str, seller: Party,
    buyer: Party, currency: str, rate: Decimal, items: Sequence[Item], references: Sequence[str] = (),
) -> dict[str, Any]:  # fmt: skip
    """An invoice ("i") or a credit note ("c") that refers to its invoice."""
    rate = Decimal(1) if currency == "EGP" else _five(rate)
    lines = [_line(i, item_code, buyer, currency, rate) for i in items]
    sales, tax = sum((s for _, s, _ in lines), Decimal(0)), sum((t for _, _, t in lines), Decimal(0))
    return {
        "issuer": _party(seller), "receiver": _party(buyer), "documentType": kind, "documentTypeVersion": "1.0",
        "dateTimeIssued": issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"), "taxpayerActivityCode": activity,
        "internalID": number, **({"references": list(references)} if references else {}),
        "invoiceLines": [line for line, _, _ in lines], "totalSalesAmount": float(sales), "totalDiscountAmount": 0,
        "netAmount": float(sales), "taxTotals": [{"taxType": "T1", "amount": float(tax)}], "extraDiscountAmount": 0,
        "totalItemsDiscountAmount": 0, "totalAmount": float(sales + tax),
    }  # fmt: skip
