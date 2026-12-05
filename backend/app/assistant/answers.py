"""Answer builders. Every figure shown to the user comes from PostgreSQL via
the existing domain services. Nothing here is remembered from conversation
history and nothing is invented: when data is missing the text says so."""

from __future__ import annotations
import re
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assistant.data_quality import is_placeholder
from app.forecasting.demand_forecast import generate_three_month_forecast
from app.forecasting.planning_demand import get_planning_demand
from app.inventory.policy import RISK_RANK, calculate_reorder_point, classify_risk, calculate_days_of_cover, calculate_suggested_order, quantize_qty
from app.inventory.stock_risk import get_item_stock_risk
from app.models import InventoryItem, InventoryTransaction, PurchaseOrder

RISK_LABELS = {
    "critical": "Critical",
    "low_stock": "Low stock",
    "no_demand_data": "No demand data",
    "normal": "Normal",
    "overstock": "Overstock",
}
MAX_LIST = 25
# Orders not yet closed. Draft and pending orders are not yet committed to a
# supplier, so they are listed here but do not reduce stock-risk quantities.
OUTSTANDING_STATUSES = ("draft", "pending", "approved", "ordered", "partially_received")


def fmt(value, places: int = 2, unit: str = "") -> str:
    if value is None:
        return "not available"
    if isinstance(value, (Decimal, float, int)):
        text = f"{float(value):,.{places}f}"
        if places and text.endswith("." + "0" * places):
            text = text[: -(places + 1)]
    else:
        text = str(value)
    return f"{text} {unit}".strip()


def money(value) -> str:
    """Currency is always shown with two decimal places."""
    return f"{float(value or 0):,.2f}"


def active_items(db: Session) -> list[InventoryItem]:
    items = db.scalars(
        select(InventoryItem)
        .where(InventoryItem.is_active.is_(True))
        .order_by(InventoryItem.id)
    ).all()

    return [
        item
        for item in items
        if not any(
            is_placeholder(value)
            for value in (
                item.item_code,
                item.item_name,
                item.unit_of_measure,
            )
        )
    ]

def risk_block(db: Session, item: InventoryItem, explain: bool = False) -> list[str]:
    risk = get_item_stock_risk(db, item.id)

    if risk is None:
        return [
            f"Stock risk for {item.item_code} ({item.item_name}) could not be calculated."
        ]

    unit = item.unit_of_measure

    order_explanation = (
        " (replenishment required)."
        if risk["requires_replenishment"]
        else " (no order needed; inventory position is already at or above the reorder point)."
    )

    lines = [
        f"Stock risk for {item.item_code} ({item.item_name}): {RISK_LABELS[risk['risk_level']]}.",
        f"- Available stock: {fmt(risk['available_quantity'], 3, unit)}.",
        f"- Average daily consumption: {fmt(risk['average_daily_consumption'], 3, unit)}"
        + (
            f" (over {risk['observed_days']} tracked days)."
            if risk["observed_days"]
            else " (no consumption recorded)."
        ),
        f"- Days of cover: {fmt(risk['days_of_cover'], 1, 'days')}.",
        f"- Lead time: {risk['lead_time_days']} days.",
        f"- Reorder point: {fmt(risk['calculated_reorder_point'], 3, unit)}.",
        f"- Open purchase orders not yet received: {fmt(risk['outstanding_open_po_quantity'], 3, unit)}.",
        f"- Suggested order quantity: {fmt(risk['suggested_order_quantity'], 3, unit)}"
        + order_explanation,
    ]

    if risk["days_of_cover"] is None:
        lines.append(
            "- Buffer above lead time: not available because days of cover cannot be calculated."
        )
    else:
        buffer_days = (
            Decimal(str(risk["days_of_cover"]))
            - Decimal(str(risk["lead_time_days"]))
        )

        if buffer_days > 0:
            lines.append(
                f"- Buffer above lead time: {fmt(buffer_days, 1, 'days')}."
            )
        elif buffer_days == 0:
            lines.append(
                "- Buffer above lead time: 0 days (stock cover equals lead time)."
            )
        else:
            lines.append(
                f"- Stock cover is {fmt(abs(buffer_days), 1, 'days')} below lead time."
            )

    if explain:
        lines += [
            "",
            "How this was calculated:",
            f"- Reorder point = average daily consumption x lead time + safety stock "
            f"= {fmt(risk['average_daily_consumption'], 3)} x {risk['lead_time_days']} + "
            f"{fmt(risk['safety_stock'], 3)}, "
            f"not lower than the configured reorder level ({fmt(risk['reorder_level'], 3)}).",
            f"- Risk is Critical when days of cover ({fmt(risk['days_of_cover'], 1)}) is within the lead time, "
            "Low stock when available stock is at or below the reorder point, and Overstock when cover exceeds "
            f"{risk['overstock_threshold_days']} days.",
            f"- Suggested order = reorder point minus inventory position ({fmt(risk['inventory_position'], 3, unit)}, "
            "available stock plus open purchase orders).",
        ]

    return lines


def stock_risk_answer(db: Session, items: list[InventoryItem], explain: bool = False):
    sections = []
    for item in items[:3]:
        sections.append("\n".join(risk_block(db, item, explain=explain)))
    if len(items) > 3:
        sections.append(f"Showing the first 3 of {len(items)} items. Ask about a specific item for more detail.")
    return "\n\n".join(sections), ["Inventory database", "Consumption analytics", "Stock-risk engine"]


def risk_ranking_answer(db: Session):
    """Returns (text, sources, shown_item_ids)."""
    eligible_items = [
        item
        for item in active_items(db)
        if not any(
            is_placeholder(value)
            for value in (item.item_code, item.item_name, item.unit_of_measure)
        )
    ]

    if not eligible_items:
        return (
            "There are no eligible inventory items to assess for stock risk. "
            "Review data quality before operational risk ranking.",
            ["Inventory database", "Data-quality checks"],
            [],
        )

    rows = []
    for item in eligible_items:
        risk = get_item_stock_risk(db, item.id)
        if risk is not None:
            rows.append((risk, item))

    if not rows:
        return (
            "No eligible inventory items have calculable stock risk.",
            ["Inventory database", "Stock-risk engine"],
            [],
        )

    rows.sort(
        key=lambda r: (
            RISK_RANK[r[0]["risk_level"]],
            r[0]["days_of_cover"]
            if r[0]["days_of_cover"] is not None
            else Decimal("999999"),
        )
    )

    lines = []
    for risk, item in rows[:MAX_LIST]:
        status = RISK_LABELS[risk["risk_level"]]

        order = (
            f"; suggested order {fmt(risk['suggested_order_quantity'], 3, item.unit_of_measure)}"
            if risk["requires_replenishment"] else ""
        )

        lines.append(
            f"- {item.item_code} ({item.item_name}): {status}; "
            f"{fmt(risk['available_quantity'], 3, item.unit_of_measure)} available; "
            f"{fmt(risk['days_of_cover'], 1, 'days')} of cover; "
            f"{risk['lead_time_days']} days lead time{order}."
        )


    needing = sum(1 for r, _ in rows if r["requires_replenishment"])
    count_label = "eligible item" if len(rows) == 1 else "eligible items"
    header = (
        f"Stock risk across {len(rows)} {count_label} "
        f"({needing} need replenishment), most urgent first:"
    )
    shown = [item.id for _, item in rows[:MAX_LIST]]

    return (
        header + "\n" + "\n".join(lines),
        ["Inventory database", "Consumption analytics", "Stock-risk engine"],
        shown,
    )


def forecast_answer(db: Session, item: InventoryItem):
    forecast = generate_three_month_forecast(db, item.id)
    if forecast is None:
        return f"I could not find an active forecast for {item.item_code}.", ["Demand forecasting engine"]
    unit = item.unit_of_measure
    if forecast["status"] == "insufficient_data":
        return (
            f"Demand forecast for {item.item_code} ({item.item_name}): not available yet.\n"
            f"{forecast['status_message']}",
            ["Consumption database", "Demand forecasting engine"],
        )
    history = "\n".join(
        f"- {p['start_date']} to {p['end_date']}: {fmt(p['total_consumption'], 3, unit)} consumed."
        for p in forecast["historical_periods"]
    )
    if forecast["status"] == "no_demand":
        return (
            f"Demand forecast for {item.item_code} ({item.item_name}): zero.\n"
            f"{forecast['status_message']}\n"
            f"Historical demand (last three complete 30-day periods):\n{history}",
            ["Consumption database", "Demand forecasting engine"],
        )
    lines = "\n".join(
        f"- Period {p['forecast_period']} ({p['start_date']} to {p['end_date']}): {fmt(p['predicted_demand'], 3, unit)}."
        for p in forecast["forecasts"]
    )
    return (
        f"Demand forecast for {item.item_code} ({item.item_name}):\n"
        f"Average demand per 30-day period: {fmt(forecast['average_monthly_demand'], 3, unit)}.\n"
        f"{lines}\n"
        f"Method: {forecast['method']}.\n"
        f"Historical demand:\n{history}\n{forecast['status_message']}",
        ["Consumption database", "Three-period moving-average forecast"],
    )


def planning_answer(db: Session, item: InventoryItem):
    planning = get_planning_demand(db, item.id)
    if planning is None:
        return f"I could not find an active item {item.item_code} for planning.", ["Demand planning engine"]
    unit = item.unit_of_measure
    if planning["forecast_status"] != "ok" and planning["forecast_status"] != "no_demand":
        return (
            f"Planning demand for {item.item_code}: not available yet.\n{planning['status_message']}",
            ["Forecasting engine", "Forecast override database"],
        )
    lines = []
    for p in planning["planning_periods"]:
        status = {
            "ai_forecast": "AI forecast",
            "manually_adjusted": f"manually adjusted by {p['adjusted_by']}"
            + (f" ({p['adjustment_reason']})" if p["adjustment_reason"] else ""),
            "no_forecast": "no forecast",
        }[p["adjustment_status"]]
        original = (
            f" (AI forecast was {fmt(p['original_ai_demand'], 3, unit)})"
            if p["adjustment_status"] == "manually_adjusted" else ""
        )
        lines.append(
            f"- Period {p['forecast_period']} ({p['start_date']} to {p['end_date']}): "
            f"{fmt(p['final_planning_demand'], 3, unit)}; {status}{original}."
        )
    return (
        f"Planning demand for {item.item_code} ({item.item_name}):\n" + "\n".join(lines)
        + "\nThe original AI forecast is never changed; overrides only affect planning.",
        ["Forecasting engine", "Forecast override database"],
    )



def purchase_orders_answer(db: Session, item: InventoryItem | None, open_only: bool):
    query = select(PurchaseOrder).order_by(PurchaseOrder.created_at.desc())

    if item is not None:
        query = query.where(PurchaseOrder.inventory_item_id == item.id)

    if open_only:
        query = query.where(PurchaseOrder.status.in_(OUTSTANDING_STATUSES))

    orders = [
        order
        for order in db.scalars(query).all()
        if not any(
            is_placeholder(value)
            for value in (order.po_number, order.supplier_name)
        )
        and not re.search(
    r"(^|[-_])test($|[-_])",
    order.po_number or "",
    flags=re.IGNORECASE,
)
    ]

    scope = f"for {item.item_code} ({item.item_name}) " if item else ""
    qualifier = "open " if open_only else ""

    if not orders:
        return (
            f"No {qualifier}purchase orders were found {scope}."
            .replace("  ", " ")
            .strip(),
            ["Purchase order database"],
        )

    lines = []
    for order in orders[:MAX_LIST]:
        lines.append(
            f"- {order.po_number}: {order.status.replace('_', ' ').title()}; supplier: {order.supplier_name}; "
            f"ordered {fmt(order.ordered_quantity, 3)}; received {fmt(order.received_quantity, 3)}; "
            f"remaining {fmt(order.remaining_quantity, 3)}."
        )

    more = "\nShowing the 25 most recent; there are more." if len(orders) > MAX_LIST else ""
    note = (
        "\nDraft and pending orders are not yet committed to a supplier, so they are not counted as incoming stock."
        if open_only else ""
    )

    return (
        f"Purchase orders {scope}({len(orders[:MAX_LIST])} shown):\n"
        + "\n".join(lines) + more + note,
        ["Purchase order database"],
    )



def inventory_detail_answer(item: InventoryItem):
    unit = item.unit_of_measure
    return (
        f"Inventory details for {item.item_code} ({item.item_name}):\n"
        f"- Category: {item.category or 'Uncategorized'}.\n"
        f"- On hand: {fmt(item.on_hand_quantity, 3, unit)}.\n"
        f"- Reserved: {fmt(item.reserved_quantity, 3, unit)}.\n"
        f"- Available: {fmt(item.available_quantity, 3, unit)}.\n"
        f"- Reorder level: {fmt(item.reorder_level, 3, unit)}.\n"
        f"- Safety stock: {fmt(item.safety_stock, 3, unit)}.\n"
        f"- Lead time: {item.lead_time_days} days.\n"
        f"- Unit cost: {money(item.unit_cost)}.",
        ["Inventory database"],
    )


def inventory_summary_answer(db: Session):
    """Returns (text, sources, shown_item_ids)."""
    items = active_items(db)
    if not items:
        return "There are no active inventory items.", ["Inventory database"], []
    lines = [
        f"- {i.item_code} ({i.item_name}): {fmt(i.available_quantity, 3, i.unit_of_measure)} available "
        f"of {fmt(i.on_hand_quantity, 3, i.unit_of_measure)} on hand."
        for i in items[:MAX_LIST]
    ]
    more = f"\nShowing {MAX_LIST} of {len(items)} items." if len(items) > MAX_LIST else ""
    shown = [i.id for i in items[:MAX_LIST]]
    return f"Current inventory position ({len(items)} active items):\n" + "\n".join(lines) + more, ["Inventory database"], shown


def valuation_answer(db: Session, item: InventoryItem | None):
    items = [item] if item else active_items(db)
    total = Decimal("0")
    for i in items:
        total += Decimal(str(i.on_hand_quantity)) * Decimal(str(i.unit_cost))
    if item:
        return (
            f"On-hand value of {item.item_code} ({item.item_name}): "
            f"{money(Decimal(str(item.on_hand_quantity)) * Decimal(str(item.unit_cost)))} "
            f"(on hand {fmt(item.on_hand_quantity, 3, item.unit_of_measure)} x unit cost {money(item.unit_cost)}).",
            ["Inventory database"],
        )
    return f"Total on-hand inventory value across {len(items)} active items: {money(total)}.", ["Inventory database"]


def scenario_answer(db: Session, item: InventoryItem, percent: float):
    risk = get_item_stock_risk(db, item.id)
    if risk is None:
        return f"I could not model a scenario for {item.item_code}.", ["Stock-risk engine"]
    base = Decimal(str(risk["average_daily_consumption"]))
    if base == 0:
        return (
            f"I can't model a demand change for {item.item_code} yet because no consumption has been recorded.",
            ["Consumption database"],
        )
    factor = Decimal(str(1 + percent / 100))
    scen_daily = quantize_qty(base * factor)
    lead = item.lead_time_days
    rop = calculate_reorder_point(scen_daily, lead, Decimal(str(item.safety_stock)), Decimal(str(item.reorder_level)))
    cover = calculate_days_of_cover(risk["available_quantity"], scen_daily)
    level = classify_risk(scen_daily, risk["available_quantity"], cover, lead, rop, risk["overstock_threshold_days"])
    suggested = calculate_suggested_order(rop, risk["inventory_position"])
    direction = "increase" if percent >= 0 else "decrease"
    unit = item.unit_of_measure
    return (
        f"What-if: demand {direction}s by {abs(percent):g}% for {item.item_code} ({item.item_name}). "
        "This is a simulation only; no live records were changed.\n"
        f"- Average daily demand: {fmt(base, 3, unit)} now, {fmt(scen_daily, 3, unit)} in the scenario.\n"
        f"- Days of cover: {fmt(risk['days_of_cover'], 1)} now, {fmt(cover, 1)} in the scenario.\n"
        f"- Reorder point: {fmt(risk['calculated_reorder_point'], 3, unit)} now, {fmt(rop, 3, unit)} in the scenario.\n"
        f"- Risk level: {RISK_LABELS[risk['risk_level']]} now, {RISK_LABELS[level]} in the scenario.\n"
        f"- Suggested order: {fmt(risk['suggested_order_quantity'], 3, unit)} now, {fmt(suggested, 3, unit)} in the scenario.",
        ["Stock-risk engine", "What-if simulation (not saved)"],
    )


# ---- Analytical answers (read-only; every figure comes from the stored record) ----

def data_quality_answer(db: Session, item: InventoryItem):
    from app.assistant.data_quality import GENERAL_RULES, assess_item

    assessed = assess_item(db, item)
    findings = assessed["findings"]
    facts = assessed["facts"]
    unit = item.unit_of_measure
    risk = get_item_stock_risk(db, item.id)
    risk_line = (
        f"Current stock-risk level: {RISK_LABELS[risk['risk_level']]}."
        if risk is not None else ""
    )

    lines = [
        f"Data-quality review for {item.item_code} ({item.item_name}), based on its stored values. "
        "This review reads the record only; no records were changed.",
        "",
        f"Stored values: code '{item.item_code}', name '{item.item_name}', unit '{unit}', "
        f"lead time {item.lead_time_days} days, safety stock {fmt(facts['safety_stock'], 3, unit)}, "
        f"reorder level {fmt(facts['reorder_level'], 3, unit)}, unit cost {money(facts['unit_cost'])}, "
        f"category {item.category or 'none'}, on hand {fmt(facts['on_hand'], 3, unit)}, "
        f"reserved {fmt(facts['reserved'], 3, unit)}.",
        f"Consumption records: {facts['consumption_records']}. Purchase orders: "
        f"{facts['all_purchase_orders']} ({facts['open_purchase_orders']} open).",
    ]
    if not findings:
        lines += ["", "No data-quality problems were found in the stored values."]
    else:
        lines += ["", f"Findings ({len(findings)}, most serious first):"]
        for number, finding in enumerate(findings, start=1):
            lines += [
                f"{number}. [{finding.severity.title()}] {finding.observation}",
                f"   Impact: {finding.impact}",
                f"   Recommendation: {finding.recommendation}",
            ]
    replenishment = (
        f"Replenishment effect: the reorder point is {fmt(facts['reorder_point'], 3, unit)} "
        f"(average daily consumption {fmt(facts['average_daily_consumption'], 3, unit)} x lead time "
        f"{item.lead_time_days} days, plus safety stock {fmt(facts['safety_stock'], 3, unit)}, or the "
        f"reorder level if that is higher). "
    )
    lines += ["", replenishment + risk_line if risk_line else replenishment.rstrip()]
    lines += [
        "",
        "Administrator handling: do not delete the record automatically. Confirm with the "
        "record owner whether it is real, test or duplicate data. Correct the fields that are "
        "wrong. If it is confirmed as test data, deactivate it only after no open purchase "
        "orders or stock depend on it.",
        "",
        "Validation rules to add:",
    ]
    lines += [f"- {rule}" for rule, _, status in GENERAL_RULES if status == "recommended"]
    return "\n".join(lines), ["Inventory database", "Data-quality review (read-only)"]


def config_answer(db: Session, item: InventoryItem, field: str | None):
    unit = item.unit_of_measure
    risk = get_item_stock_risk(db, item.id)
    rop = fmt(risk["calculated_reorder_point"], 3, unit) if risk else "not available"
    avg = fmt(risk["average_daily_consumption"], 3, unit) if risk else "not available"

    if field == "lead_time_days":
        if item.lead_time_days == 0:
            body = (
                f"{item.item_code} ({item.item_name}) is stored with a lead time of 0 days. "
                "The record does not say why. A zero lead time is valid for items made in-house, "
                "but unusual for purchased items.\n"
                f"Effect: the reorder point is average daily consumption ({avg}) x 0 days, plus "
                f"safety stock ({fmt(item.safety_stock, 3, unit)}), which gives {rop}. Lead time "
                "does not add any buffer, so replenishment is only triggered at that level."
            )
        else:
            body = (
                f"{item.item_code} ({item.item_name}) has a lead time of {item.lead_time_days} days. "
                f"The reorder point is average daily consumption ({avg}) x {item.lead_time_days} days, "
                f"plus safety stock ({fmt(item.safety_stock, 3, unit)}), which gives {rop}."
            )
        return body + "\nNo records were changed.", ["Inventory database", "Stock-risk engine"]

    descriptions = {
        "safety_stock": f"Safety stock is {fmt(item.safety_stock, 3, unit)}. It adds to the reorder point "
                        f"as a buffer against demand above average, giving a reorder point of {rop}.",
        "reorder_level": f"The configured reorder level is {fmt(item.reorder_level, 3, unit)}. The system "
                         f"uses the higher of this and the calculated reorder point ({rop}).",
        "unit_cost": f"The unit cost is {money(item.unit_cost)}. It is used to value stock "
                     f"({money(Decimal(str(item.on_hand_quantity)) * Decimal(str(item.unit_cost)))} on hand).",
        "unit_of_measure": f"Quantities are reported in '{unit}'. Every stock and order figure for this item "
                           "uses this unit.",
        "category": f"Category is {item.category or 'not recorded'}. It is used for grouping and filtering only.",
        "reserved_quantity": f"Reserved stock is {fmt(item.reserved_quantity, 3, unit)}. It is subtracted from "
                             "on-hand stock to give available stock.",
    }
    if field in descriptions:
        return f"{item.item_code} ({item.item_name}): " + descriptions[field] + "\nNo records were changed.", \
            ["Inventory database"]

    settings_text = "\n".join([
        f"- Lead time: {item.lead_time_days} days (drives the reorder point).",
        f"- Safety stock: {fmt(item.safety_stock, 3, unit)} (buffer above average demand).",
        f"- Reorder level: {fmt(item.reorder_level, 3, unit)} (minimum threshold).",
        f"- Unit cost: {money(item.unit_cost)} (valuation).",
        f"- Unit of measure: {unit}.",
        f"- Category: {item.category or 'not recorded'}.",
    ])
    return (
        f"Configuration of {item.item_code} ({item.item_name}):\n{settings_text}\n"
        f"Reorder point: {rop}. No records were changed.",
        ["Inventory database", "Stock-risk engine"],
    )


def validation_rules_answer(db: Session, item: InventoryItem | None):
    from app.assistant.data_quality import GENERAL_RULES, assess_item

    enforced = [(rule, by) for rule, by, status in GENERAL_RULES if status == "enforced"]
    recommended = [rule for rule, _, status in GENERAL_RULES if status == "recommended"]
    lines = ["Validation rules an administrator should check:", "", "Already enforced by the system:"]
    lines += [f"- {rule}" for rule, _ in enforced]
    lines += ["", "Recommended, not yet enforced:"]
    lines += [f"- {rule}" for rule in recommended]
    sources = ["Validation rule set (read-only)"]
    if item is not None:
        assessed = assess_item(db, item)
        lines += ["", f"Checks against {item.item_code} ({item.item_name}):"]
        if assessed["findings"]:
            lines += [f"- [{f.severity.title()}] {f.observation}" for f in assessed["findings"]]
        else:
            lines.append("- No problems found in the stored values.")
        sources.append("Inventory database")
    lines += ["", "No records were changed."]
    return "\n".join(lines), sources


def inventory_transactions_answer(db: Session, message: str):
    """Backward-compatible read-only transaction analytics."""
    answer, sources, _ = inventory_transactions_answer_with_context(
        db,
        message,
        {},
    )
    return answer, sources


def inventory_transactions_answer_with_context(
    db: Session,
    message: str,
    previous_filters: dict | None = None,
):
    """Read-only transaction analytics with filter-only conversation context."""
    import re
    from datetime import date

    message_lower = message.lower()
    filters = dict(previous_filters or {})

    # Detect purchase-order references before item codes.
    po_match = re.search(
        r"\bPO[-_][A-Z0-9-]+\b",
        message,
        re.IGNORECASE,
    )
    new_po = po_match.group(0).upper() if po_match else None

    new_item_code = None
    if not new_po:
        code_match = re.search(
            r"\b[A-Z]{2,}-\d+\b",
            message,
            re.IGNORECASE,
        )
        if code_match:
            candidate = code_match.group(0).upper()
            if not candidate.startswith("PO-"):
                new_item_code = candidate

    # Explicit new PO or item code replaces the conflicting saved filter.
    if new_po:
        filters["po_number"] = new_po
        filters.pop("item_code", None)
    elif new_item_code:
        filters["item_code"] = new_item_code
        filters.pop("po_number", None)

    # Resolve descriptions from transaction history, not current inventory.
    # A newly mentioned description replaces the previous item/PO scope.
    if not new_po and not new_item_code:
        known_items = db.execute(
            select(
                InventoryTransaction.item_code,
                InventoryTransaction.description,
            ).distinct()
        ).all()

        matches = [
            (code, description)
            for code, description in known_items
            if description and description.lower() in message_lower
        ]
        matched_codes = list(dict.fromkeys(code for code, _ in matches))

        if len(matched_codes) == 1:
            filters["item_code"] = matched_codes[0]
            filters.pop("po_number", None)
        elif len(matched_codes) > 1:
            return (
                "Your question matches multiple transaction items: "
                + ", ".join(matched_codes)
                + ". Please specify one item code.",
                ["Inventory transaction database"],
                previous_filters or {},
            )

    # Explicit dates replace the saved date range.
    dates = re.findall(
        r"\b\d{4}-\d{2}-\d{2}\b",
        message,
    )

    if dates:
        try:
            parsed_dates = [
                date.fromisoformat(value)
                for value in dates[:2]
            ]
        except ValueError:
            return (
                "I couldn't understand the date. Please use YYYY-MM-DD.",
                ["Inventory transaction database"],
                previous_filters or {},
            )

        if len(parsed_dates) == 1:
            filters["start_date"] = parsed_dates[0].isoformat()
            filters["end_date"] = parsed_dates[0].isoformat()
        else:
            start_date, end_date = parsed_dates

            if start_date > end_date:
                return (
                    "The start date must be on or before the end date.",
                    ["Inventory transaction database"],
                    previous_filters or {},
                )

            filters["start_date"] = start_date.isoformat()
            filters["end_date"] = end_date.isoformat()

    # Match transaction types using their meaningful words.
    # This allows "adjustments" to match "Inventory Adjustment".
        # Match transaction types using their meaningful words.
    # This allows "adjustments" to match "Inventory Adjustment".
    known_types = db.scalars(
        select(InventoryTransaction.transaction_type).distinct()
    ).all()

    normalized_message = re.sub(r"[^a-z0-9]+", " ", message_lower)
    message_words = set(normalized_message.split())

    matched_types = []

    for transaction_type in known_types:
        if not transaction_type:
            continue

        type_words = set(
            re.sub(
                r"[^a-z0-9]+",
                " ",
                transaction_type.lower(),
            ).split()
        )

        meaningful_words = type_words - {"inventory", "transaction"}

        if meaningful_words and all(
            word in message_words or f"{word}s" in message_words
            for word in meaningful_words
        ):
            matched_types.append(transaction_type)

    if len(matched_types) == 1:
        filters["transaction_type"] = matched_types[0]
    elif len(matched_types) > 1:
        return (
            "Your question mentions multiple transaction types. "
            "Please specify one transaction type at a time.",
            ["Inventory transaction database"],
            previous_filters or {},
        )

    # Build a fresh query from the merged filter criteria.
    item_code = filters.get("item_code")
    po_number = filters.get("po_number")

    query = select(InventoryTransaction)

    if item_code:
        query = query.where(
            InventoryTransaction.item_code == item_code
        )

    if po_number:
        query = query.where(
            func.upper(InventoryTransaction.po_number) == po_number.upper()
        )

    if filters.get("start_date"):
        query = query.where(
            InventoryTransaction.transaction_date
            >= date.fromisoformat(filters["start_date"])
        )

    if filters.get("end_date"):
        query = query.where(
            InventoryTransaction.transaction_date
            <= date.fromisoformat(filters["end_date"])
        )

    if filters.get("transaction_type"):
        query = query.where(
            func.lower(InventoryTransaction.transaction_type)
            == filters["transaction_type"].lower()
        )

    # All aggregate queries use the same filters as the detail query.
    filtered_ids = query.with_only_columns(
        InventoryTransaction.id
    ).order_by(None).subquery()

    count, total_valuation = db.execute(
        select(
            func.count(InventoryTransaction.id),
            func.coalesce(
                func.sum(InventoryTransaction.valuation),
                0,
            ),
        ).where(
            InventoryTransaction.id.in_(select(filtered_ids.c.id))
        )
    ).one()

    if count == 0:
        subject = ""

        if item_code:
            subject += f" for {item_code}"

        if po_number:
            subject += f" for purchase order {po_number}"

        return (
            f"No transaction records were found{subject}. "
            "No inventory records were changed.",
            ["Inventory transaction database"],
            filters,
        )

    by_uom = (
        "by unit" in message_lower
        or "by uom" in message_lower
        or "unit of measure" in message_lower
    )

    by_item = (
        "by item" in message_lower
        or "per item" in message_lower
        or "item-wise" in message_lower
    )

    heading = "Inventory transaction analysis"

    if item_code:
        description = db.scalar(
            select(InventoryTransaction.description)
            .where(InventoryTransaction.item_code == item_code)
            .limit(1)
        )
        heading += f" for {item_code}"

        if description:
            heading += f" ({description})"

    if po_number:
        heading += f" for purchase order {po_number}"

    lines = [
        heading + ":",
        f"- Transaction records: {count}",
        f"- Total recorded valuation: {money(total_valuation)}",
    ]

    # Never combine quantities expressed in different units.
    if by_item:
        item_rows = db.execute(
            select(
                InventoryTransaction.item_code,
                InventoryTransaction.description,
                InventoryTransaction.uom,
                func.count(InventoryTransaction.id),
                func.coalesce(
                    func.sum(
                        InventoryTransaction.transaction_quantity
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(InventoryTransaction.valuation),
                    0,
                ),
            )
            .where(
                InventoryTransaction.id.in_(select(filtered_ids.c.id))
            )
            .group_by(
                InventoryTransaction.item_code,
                InventoryTransaction.description,
                InventoryTransaction.uom,
            )
            .order_by(InventoryTransaction.item_code)
        ).all()

        lines.extend(["", "Summary by item:"])

        for (
            code,
            description,
            uom,
            item_count,
            quantity,
            valuation,
        ) in item_rows:
            label = (
                f"{code} ({description})"
                if description
                else code
            )

            lines.append(
                f"- {label}: {item_count} records | "
                f"Signed quantity: {fmt(quantity, 3, uom)} | "
                f"Valuation: {money(valuation)}"
            )

    else:
        uom_rows = db.execute(
            select(
                InventoryTransaction.uom,
                func.sum(
                    InventoryTransaction.transaction_quantity
                ),
            )
            .where(
                InventoryTransaction.id.in_(select(filtered_ids.c.id))
            )
            .group_by(InventoryTransaction.uom)
            .order_by(InventoryTransaction.uom)
        ).all()

        if len(uom_rows) == 1:
            lines.append(
                f"- Signed transaction quantity: "
                f"{fmt(uom_rows[0][1], 3)}"
            )

        lines.extend(["", "Signed transaction quantity by unit:"])

        for uom, quantity in uom_rows:
            lines.append(
                f"- {uom}: {fmt(quantity, 3)}"
            )

    # Show individual records for history/list requests.
    show_records = (
        any(
            word in message_lower
            for word in (
                "show",
                "list",
                "history",
                "details",
                "records",
            )
        )
        and not by_item
        and not by_uom
    )

    if show_records:
        records = db.scalars(
            query.order_by(
                InventoryTransaction.transaction_date.desc(),
                InventoryTransaction.id.desc(),
            ).limit(10)
        ).all()

        lines.extend(["", "Recent transaction records:"])

        for record in records:
            po = (
                f" | PO: {record.po_number}"
                if record.po_number
                else ""
            )

            lines.append(
                f"- {record.transaction_date}: "
                f"{record.transaction_type} | "
                f"{record.item_code} | "
                f"{fmt(record.transaction_quantity, 3, record.uom)} | "
                f"Valuation: {money(record.valuation)}{po}"
            )

        if count > len(records):
            lines.append(
                f"- Showing {len(records)} of {count} records."
            )

    lines.extend([
        "",
        "Quantities retain their original signs from the source records.",
        "These transaction figures do not change current inventory balances.",
    ])

    return (
        "\n".join(lines),
        ["Inventory transaction database"],
        filters,
    )