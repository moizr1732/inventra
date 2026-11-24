"""Read-only data-quality assessment of a single inventory item.

Every check reads the item's stored values or its existing consumption and
purchase-order records. No rule refers to a specific item. Nothing here writes
to the database or changes a record.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.inventory.consumption_analytics import get_consumption_analytics
from app.models import InventoryItem, PurchaseOrder

# Values that are almost always placeholders rather than real names or codes.
PLACEHOLDER_TOKENS = frozenset({
    "string", "test", "tbd", "todo", "xxx", "n/a", "na", "none", "null", "undefined",
    "unknown", "placeholder", "sample", "dummy", "lorem", "?", "-",
})
OPEN_PO_STATUSES = ("draft", "pending", "approved", "ordered", "partially_received")
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


def is_placeholder(value: str | None) -> bool:
    if value is None:
        return True
    text = str(value).strip().lower()
    if not text:
        return True
    return text in PLACEHOLDER_TOKENS or set(text) <= set("x?-_.")


@dataclass
class Finding:
    field: str
    severity: str        # high | medium | low
    observation: str     # what is stored, with the actual value
    impact: str          # effect on replenishment or reporting, with actual figures
    recommendation: str  # validation rule or administrator action


def assess_item(db: Session, item: InventoryItem) -> dict:
    analytics = get_consumption_analytics(db=db, item_id=item.id)
    average = Decimal(str(analytics["average_daily_consumption"]))
    reorder_point = Decimal(str(analytics["reorder_point"]))
    records = analytics["records_count"]

    open_pos = db.scalar(
        select(func.count(PurchaseOrder.id)).where(
            PurchaseOrder.inventory_item_id == item.id,
            PurchaseOrder.status.in_(OPEN_PO_STATUSES),
        )
    ) or 0
    any_pos = db.scalar(
        select(func.count(PurchaseOrder.id)).where(PurchaseOrder.inventory_item_id == item.id)
    ) or 0

    name_key = (item.item_name or "").strip().lower()
    duplicates = [
        code for (code,) in db.execute(
            select(InventoryItem.item_code).where(
                InventoryItem.is_active.is_(True),
                InventoryItem.id != item.id,
                func.lower(func.trim(InventoryItem.item_name)) == name_key,
            )
        ).all()
    ]

    on_hand = Decimal(str(item.on_hand_quantity))
    safety = Decimal(str(item.safety_stock))
    unit_cost = Decimal(str(item.unit_cost))
    findings: list[Finding] = []

    if is_placeholder(item.item_code):
        findings.append(Finding(
            "item_code", "high",
            f"The item code is '{item.item_code}', which is a placeholder value.",
            "Reports, risk rankings and purchase orders identify this item by its code. "
            "Anyone reading them cannot tell this record apart from a real item, and any "
            "replenishment decision made from it is made against an unidentified product.",
            "Require a unique, non-placeholder item code. Reject codes matching common "
            "placeholder words (for example string, test, TBD, xxx).",
        ))
    if is_placeholder(item.item_name):
        findings.append(Finding(
            "item_name", "high",
            f"The item name is '{item.item_name}', which is a placeholder value.",
            "Every list and report shows this name, so the record cannot be identified "
            "from the screen. Risk, forecast and purchase-order answers name this product "
            "to the user.",
            "Require a descriptive item name, and reject placeholder names at entry.",
        ))
    if is_placeholder(item.unit_of_measure):
        findings.append(Finding(
            "unit_of_measure", "high",
            f"The unit of measure is '{item.unit_of_measure}', which is not a unit.",
            "Quantities are reported with this unit (for example '0 "
            f"{item.unit_of_measure}'), so stock, reorder and order quantities cannot be "
            "read or converted, and purchase quantities may be entered in the wrong unit.",
            "Restrict unit of measure to a controlled list of units (for example m, kg, pcs, L).",
        ))
    if item.lead_time_days == 0:
        if average > 0:
            findings.append(Finding(
                "lead_time_days", "high",
                "Lead time is 0 days.",
                f"The reorder point is {_fmt(reorder_point)}: average daily consumption "
                f"({_fmt(average)}) x 0 days, plus safety stock ({_fmt(safety)}), or the reorder "
                "level if that is higher. With no lead time the system only flags a shortage "
                "when stock reaches that level, so an order would be raised too late to cover "
                "any supplier delivery.",
                "Require a lead time greater than zero for purchased items. Allow zero only "
                "for in-house items and record the reason.",
            ))
        else:
            findings.append(Finding(
                "lead_time_days", "medium",
                "Lead time is 0 days.",
                "No consumption is recorded, so the zero lead time has no effect on current "
                "calculations. It will affect replenishment as soon as demand is recorded.",
                "Require a lead time greater than zero for purchased items before demand is recorded.",
            ))
    if safety == 0 and item.lead_time_days > 0 and average > 0:
        findings.append(Finding(
            "safety_stock", "medium",
            "Safety stock is 0.",
            f"The reorder point ({_fmt(reorder_point)}) covers average demand over the lead time "
            f"only. Any demand above average during the {item.lead_time_days}-day lead time "
            "causes a shortage with no buffer.",
            "Require safety stock to be set explicitly, even if the value is small.",
        ))
    if unit_cost == 0 and on_hand > 0:
        findings.append(Finding(
            "unit_cost", "medium",
            f"Unit cost is 0 while {_fmt(on_hand)} {item.unit_of_measure} are on hand.",
            "Stock value is reported as 0 for this item, so valuation and purchasing budgets "
            "understate the exposure.",
            "Require a unit cost greater than zero for any item that holds stock.",
        ))
    if not item.category:
        findings.append(Finding(
            "category", "low",
            "No category is recorded.",
            "Category reports and filters cannot group this item with related items.",
            "Make category required for reporting.",
        ))
    if on_hand == 0 and records == 0 and any_pos == 0:
        findings.append(Finding(
            "activity", "medium",
            "The record has no stock, no consumption and no purchase orders.",
            "It still appears in lists, risk rankings and forecast queries, so it can be "
            "mistaken for a real item that needs attention.",
            "Flag records with no activity for administrator review. Deactivate them rather "
            "than deleting them, after confirming they are not in use.",
        ))
    elif records == 0 and on_hand > 0:
        findings.append(Finding(
            "consumption", "low",
            "No consumption is recorded for this item.",
            "Risk is reported as 'no demand data' and no forecast is possible until consumption "
            "history exists.",
            "Record consumption from the point the item is first used.",
        ))
    if duplicates:
        findings.append(Finding(
            "item_name", "medium",
            f"{len(duplicates)} other active item(s) share this name: {', '.join(duplicates[:5])}.",
            "Two active records with the same name are easy to confuse when ordering, so "
            "stock may be consumed or ordered against the wrong record.",
            "Require item names to be unique among active items, or show the item code beside the name.",
        ))
    if open_pos and any(f.severity == "high" for f in findings):
        findings.append(Finding(
            "purchase_orders", "low",
            f"{open_pos} open purchase order(s) reference this item.",
            "The record cannot be deactivated safely while these orders are open.",
            "Resolve or close the open purchase orders before changing or deactivating this record.",
        ))

    findings.sort(key=lambda f: SEVERITY_RANK[f.severity])
    return {
        "item": item,
        "findings": findings,
        "facts": {
            "lead_time_days": item.lead_time_days,
            "safety_stock": safety,
            "reorder_level": Decimal(str(item.reorder_level)),
            "unit_cost": unit_cost,
            "on_hand": on_hand,
            "reserved": Decimal(str(item.reserved_quantity)),
            "average_daily_consumption": average,
            "reorder_point": reorder_point,
            "consumption_records": records,
            "open_purchase_orders": open_pos,
            "all_purchase_orders": any_pos,
        },
    }


def _fmt(value: Decimal) -> str:
    text = f"{float(value):,.3f}".rstrip("0").rstrip(".")
    return text or "0"


GENERAL_RULES = [
    # (rule, enforced today by, status)
    ("Item codes are unique.", "database unique constraint", "enforced"),
    ("On-hand, reserved, reorder level, safety stock and unit cost cannot be negative.", "database check constraints", "enforced"),
    ("Reserved stock cannot exceed on-hand stock.", "database check constraint", "enforced"),
    ("Lead time cannot be negative.", "database check constraint", "enforced"),
    ("Consumption must be positive and cannot be dated in the future.", "database constraint and API check", "enforced"),
    ("Item codes and names are not placeholder values (for example string, test, TBD).", "", "recommended"),
    ("Unit of measure comes from a controlled list of units.", "", "recommended"),
    ("Lead time is greater than zero for purchased items.", "", "recommended"),
    ("Unit cost is greater than zero for any item that holds stock.", "", "recommended"),
    ("Item names are unique among active items, or are shown with the item code.", "", "recommended"),
    ("Records with no stock, consumption or purchase orders are flagged for review, not deleted.", "", "recommended"),
]
