
import argparse
import sys
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.database.connection import SessionLocal
from app.models import InventoryTransaction


COLUMN_MAP = {
    "Org From": "org_from",
    "Sub Inventory From": "sub_inventory_from",
    "Transaction Type": "transaction_type",
    "Sale Order": "sale_order",
    "PO #": "po_number",
    "Item Code": "item_code",
    "Description": "description",
    "Job": "job",
    "Lot#": "lot_number",
    "Locator": "locator",
    "To Locator": "to_locator",
    "Transaction Date": "transaction_date",
    "Transaction": "transaction_quantity",
    "UOM": "uom",
    "Org TO": "org_to",
    "Sub Inventory": "sub_inventory",
    "Request NO": "request_no",
    "Rate": "rate",
    "Valuation": "valuation",
    "Requested by": "requested_by",
    "Created By": "created_by",
    "Issued By": "issued_by",
    "Created On": "created_on",
    "Department": "department",
    "Gate Pass": "gate_pass",
    "Item category": "item_category",
    "Machine New Tag Number": "machine_new_tag_number",
    "comments": "comments",
}

REQUIRED_FIELDS = {
    "transaction_type",
    "item_code",
    "transaction_date",
    "transaction_quantity",
    "uom",
}

DATE_FIELDS = {"transaction_date", "created_on"}
DECIMAL_FIELDS = {"transaction_quantity", "rate", "valuation"}


def optional_text(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_date(value, field, row_number):
    if value is None or value == "":
        if field in REQUIRED_FIELDS:
            raise ValueError(f"Excel row {row_number}: {field} is required.")
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    for date_format in (
        "%d-%b-%y",
        "%d-%b-%Y",
        "%Y-%m-%d",
        "%d/%m/%Y",
    ):
        try:
            return datetime.strptime(str(value).strip(), date_format).date()
        except ValueError:
            continue

    raise ValueError(
        f"Excel row {row_number}: invalid {field} value {value!r}."
    )


def parse_decimal(value, field, row_number):
    if value is None or str(value).strip() == "":
        if field in REQUIRED_FIELDS:
            raise ValueError(f"Excel row {row_number}: {field} is required.")
        return None

    try:
        result = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise ValueError(
            f"Excel row {row_number}: invalid {field} value {value!r}."
        )

    if not result.is_finite():
        raise ValueError(
            f"Excel row {row_number}: {field} must be a finite number."
        )

    return result


def build_payload(header_positions, values, file_name, sheet_name, row_number):
    payload = {
        "source_file": file_name,
        "source_sheet": sheet_name,
        "source_row_number": row_number,
    }

    for excel_header, model_field in COLUMN_MAP.items():
        position = header_positions[excel_header]
        value = values[position] if position < len(values) else None

        if model_field in DATE_FIELDS:
            payload[model_field] = parse_date(
                value, model_field, row_number
            )
        elif model_field in DECIMAL_FIELDS:
            payload[model_field] = parse_decimal(
                value, model_field, row_number
            )
        else:
            payload[model_field] = optional_text(value)

    for field in REQUIRED_FIELDS:
        if payload.get(field) is None:
            raise ValueError(
                f"Excel row {row_number}: {field} cannot be empty."
            )

    return payload


def import_workbook(file_path: Path, sheet_name: str):
    workbook = load_workbook(
        filename=file_path,
        read_only=True,
        data_only=True,
    )

    try:
        if sheet_name not in workbook.sheetnames:
            raise ValueError(
                f"Sheet {sheet_name!r} not found. "
                f"Available sheets: {workbook.sheetnames}"
            )

        worksheet = workbook[sheet_name]
        header_values = next(
            worksheet.iter_rows(min_row=1, max_row=1, values_only=True)
        )

        headers = [
            str(value).strip() if value is not None else ""
            for value in header_values
        ]

        if len(headers) != len(set(headers)):
            raise ValueError("The Excel file contains duplicate column headers.")

        header_positions = {
            header: index
            for index, header in enumerate(headers)
        }

        missing = [
            header for header in COLUMN_MAP
            if header not in header_positions
        ]

        if missing:
            raise ValueError(
                "Missing required Excel columns: " + ", ".join(missing)
            )

        payloads = []

        for row_number, values in enumerate(
            worksheet.iter_rows(min_row=2, values_only=True),
            start=2,
        ):
            if not any(
                value is not None and str(value).strip() != ""
                for value in values
            ):
                continue

            payloads.append(
                build_payload(
                    header_positions,
                    values,
                    file_path.name,
                    sheet_name,
                    row_number,
                )
            )

        if not payloads:
            raise ValueError("No transaction records were found in the workbook.")

    finally:
        workbook.close()

    inserted = 0
    skipped = 0

    with SessionLocal() as db:
        try:
            for payload in payloads:
                statement = (
                    pg_insert(InventoryTransaction)
                    .values(**payload)
                    .on_conflict_do_nothing(
                        constraint="uq_inventory_transaction_source_row"
                    )
                )

                result = db.execute(statement)

                if result.rowcount:
                    inserted += 1
                else:
                    skipped += 1

            db.commit()

            total_for_file = db.scalar(
                select(func.count())
                .select_from(InventoryTransaction)
                .where(
                    InventoryTransaction.source_file == file_path.name,
                    InventoryTransaction.source_sheet == sheet_name,
                )
            )

        except Exception:
            db.rollback()
            raise

    print("Excel transaction import completed.")
    print(f"Workbook: {file_path.name}")
    print(f"Sheet: {sheet_name}")
    print(f"Rows read: {len(payloads)}")
    print(f"New records inserted: {inserted}")
    print(f"Duplicate records skipped: {skipped}")
    print(f"Total records stored for this file: {total_for_file}")
    print("Current inventory stock balances changed: 0")


def main():
    parser = argparse.ArgumentParser(
        description="Import Excel transaction history into Inventra."
    )
    parser.add_argument("--file", required=True, type=Path)
    parser.add_argument(
        "--sheet",
        default="Anonymized Data",
    )

    args = parser.parse_args()
    file_path = args.file.resolve()

    if not file_path.is_file():
        parser.error(f"Excel file not found: {file_path}")

    try:
        import_workbook(file_path, args.sheet)
    except Exception as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
