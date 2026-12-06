
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


EXPECTED_HEADERS = (
    "Org From",
    "Sub Inventory From",
    "Transaction Type",
    "Sale Order",
    "PO #",
    "Item Code",
    "Description",
    "Job",
    "Lot#",
    "Locator",
    "To Locator",
    "Transaction Date",
    "Transaction",
    "UOM",
    "Org TO",
    "Sub Inventory",
    "Request NO",
    "Rate",
    "Valuation",
    "Requested by",
    "Created By",
    "Issued By",
    "Created On",
    "Department",
    "Gate Pass",
    "Item category",
    "Machine New Tag Number",
    "comments",
)


COLUMN_MAPPING = {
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


REQUIRED_HEADERS = (
    "Transaction Type",
    "Item Code",
    "Transaction Date",
    "Transaction",
    "UOM",
)


TEXT_LENGTHS = {
    "org_from": 100,
    "sub_inventory_from": 150,
    "transaction_type": 100,
    "sale_order": 100,
    "po_number": 100,
    "item_code": 100,
    "description": 255,
    "job": 100,
    "lot_number": 100,
    "locator": 100,
    "to_locator": 100,
    "uom": 30,
    "org_to": 100,
    "sub_inventory": 150,
    "request_no": 100,
    "requested_by": 150,
    "created_by": 150,
    "issued_by": 150,
    "department": 150,
    "gate_pass": 100,
    "item_category": 150,
    "machine_new_tag_number": 150,
    "comments": None,
}


NUMERIC_FIELDS = {
    "Transaction": ("transaction_quantity", 14, 3),
    "Rate": ("rate", 16, 4),
    "Valuation": ("valuation", 18, 2),
}


DATE_FIELDS = {
    "Transaction Date",
    "Created On",
}


@dataclass(frozen=True)
class ParsedTransactionRow:
    source_file: str
    source_sheet: str
    source_row_number: int
    raw_source_data: dict[str, Any]
    values: dict[str, Any]


@dataclass(frozen=True)
class ParsedWorkbook:
    source_file: str
    source_sheet: str
    rows: tuple[ParsedTransactionRow, ...]


class AGIWorkbookValidationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        message = "AGI workbook validation failed:\n" + "\n".join(
            f"- {error}" for error in errors
        )
        super().__init__(message)


def _is_blank(value: Any) -> bool:
    return value is None or (
        isinstance(value, str) and not value.strip()
    )


def _json_safe(value: Any) -> Any:
    """Convert an Excel value into a JSON-compatible value."""
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, date):
        return value.isoformat()

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(
                "Non-finite numeric value is not supported."
            )
        return value

    if isinstance(value, (str, int, bool)):
        return value

    raise ValueError(
        f"Unsupported Excel cell value type: {type(value).__name__}"
    )


def _parse_text(
    value: Any,
    field_name: str,
    max_length: int | None,
) -> str | None:
    if _is_blank(value):
        return None

    if isinstance(value, bool):
        raise ValueError(
            f"{field_name} cannot be a boolean."
        )

    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(
            f"{field_name} contains a non-finite number."
        )

    if isinstance(value, str):
        result = value.strip()
    elif isinstance(value, (int, float, Decimal)):
        result = str(value)
    else:
        raise ValueError(
            f"{field_name} must contain a text-compatible value."
        )

    if not result:
        return None

    if max_length is not None and len(result) > max_length:
        raise ValueError(
            f"{field_name} exceeds the maximum length "
            f"of {max_length}."
        )

    return result


def _parse_date(
    value: Any,
    field_name: str,
) -> date | None:
    if _is_blank(value):
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if not isinstance(value, str):
        raise ValueError(
            f"{field_name} must contain a valid date."
        )

    text_value = value.strip()

    supported_formats = (
        "%Y-%m-%d",
        "%d-%b-%y",
        "%d-%b-%Y",
    )

    for date_format in supported_formats:
        try:
            return datetime.strptime(
                text_value,
                date_format,
            ).date()
        except ValueError:
            continue

    raise ValueError(
        f"{field_name} has an unsupported date format: "
        f"{text_value!r}."
    )


def _parse_decimal(
    value: Any,
    field_name: str,
    precision: int,
    scale: int,
) -> Decimal | None:
    if _is_blank(value):
        return None

    if isinstance(value, bool):
        raise ValueError(
            f"{field_name} cannot be a boolean."
        )

    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise ValueError(
            f"{field_name} must contain a valid number."
        ) from None

    if not result.is_finite():
        raise ValueError(
            f"{field_name} must be a finite number."
        )

    
    decimal_tuple = result.as_tuple()
    exponent = decimal_tuple.exponent

    if not isinstance(exponent, int):
        raise ValueError(
            f"{field_name} has an invalid decimal exponent."
        )

    decimal_places = max(-exponent, 0)

    integer_digits = max(
        len(decimal_tuple.digits) + exponent,
        0,
    )

    if decimal_places > scale:
        raise ValueError(
            f"{field_name} supports at most {scale} decimal places."
        )

    if integer_digits > precision - scale:
        raise ValueError(
            f"{field_name} exceeds its supported numeric precision."
        )

    return result



def _validate_headers(worksheet: Any) -> dict[str, int]:
    header_cells = worksheet[1]

    normalized_headers = [
        str(cell.value).strip() if cell.value is not None else ""
        for cell in header_cells
    ]

    errors: list[str] = []

    seen: set[str] = set()
    duplicates: list[str] = []

    for header in normalized_headers:
        if not header:
            continue

        if header in seen and header not in duplicates:
            duplicates.append(header)

        seen.add(header)

    if duplicates:
        errors.append(
            f"Duplicate headers: {', '.join(duplicates)}."
        )

    actual_headers = {
        header for header in normalized_headers if header
    }

    expected_headers = set(EXPECTED_HEADERS)

    missing = sorted(expected_headers - actual_headers)
    unexpected = sorted(actual_headers - expected_headers)

    if missing:
        errors.append(
            f"Missing workbook columns: {', '.join(missing)}."
        )

    if unexpected:
        errors.append(
            f"Unexpected workbook columns: {', '.join(unexpected)}."
        )

    if errors:
        raise AGIWorkbookValidationError(errors)

    # Keep the actual Excel column positions.
    # This supports reordered columns.
    return {
        header: index
        for index, header in enumerate(normalized_headers)
        if header
    }

def _parse_row(
    row_values: dict[str, Any],
    source_file: str,
    source_sheet: str,
    row_number: int,
) -> ParsedTransactionRow:

    # Preserve the original Excel values separately.
    raw_source_data = {
        header: _json_safe(row_values.get(header))
        for header in EXPECTED_HEADERS
    }

    values: dict[str, Any] = {}

    for header, model_field in COLUMN_MAPPING.items():
        cell_value = row_values.get(header)

        if header in DATE_FIELDS:
            values[model_field] = _parse_date(
                cell_value,
                header,
            )
            continue

        if header in NUMERIC_FIELDS:
            _, precision, scale = NUMERIC_FIELDS[header]

            values[model_field] = _parse_decimal(
                cell_value,
                header,
                precision,
                scale,
            )
            continue

        values[model_field] = _parse_text(
            cell_value,
            header,
            TEXT_LENGTHS[model_field],
        )

    for header in REQUIRED_HEADERS:
        model_field = COLUMN_MAPPING[header]

        if values[model_field] is None:
            raise ValueError(
                f"Required field {header!r} is blank."
            )

    return ParsedTransactionRow(
        source_file=source_file,
        source_sheet=source_sheet,
        source_row_number=row_number,
        raw_source_data=raw_source_data,
        values=values,
    )


def parse_agi_workbook(
    file_path: str | Path,
    sheet_name: str | None = None,
) -> ParsedWorkbook:
    """
    Read and validate an AGI Excel workbook.

    This function does not write to the database.

    Every non-empty transaction row must pass validation.
    If any row is invalid, the function raises an error
    instead of returning a partially parsed workbook.
    """
    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Workbook does not exist: {path}"
        )

    if path.suffix.lower() != ".xlsx":
        raise ValueError(
            "Only .xlsx workbooks are supported."
        )

    workbook = load_workbook(
        filename=path,
        read_only=True,
        data_only=False,
    )

    try:
        
        if sheet_name is None:
            worksheet = workbook.active

            if worksheet is None:
                raise ValueError(
                    "The Excel workbook does not contain an active worksheet."
                )
        else:
            if sheet_name not in workbook.sheetnames:
                raise ValueError(
                    f"Worksheet {sheet_name!r} was not found. "
                    f"Available sheets: "
                    f"{', '.join(workbook.sheetnames)}."
                )

            worksheet = workbook[sheet_name]


        header_indexes = _validate_headers(worksheet)

        errors: list[str] = []
        parsed_rows: list[ParsedTransactionRow] = []

        mapped_indexes = set(header_indexes.values())

        for row_number, cells in enumerate(
            worksheet.iter_rows(
                min_row=2,
                max_col=worksheet.max_column,
            ),
            start=2,
        ):
            row_values = {
                header: cells[index].value
                for header, index in header_indexes.items()
            }

            unmapped_columns = [
                get_column_letter(index + 1)
                for index, cell in enumerate(cells)
                if index not in mapped_indexes
                and not _is_blank(cell.value)
            ]

            if unmapped_columns:
                errors.append(
                    f"Row {row_number}: data found in columns with no "
                    f"header: {', '.join(unmapped_columns)}."
                )
                continue

            if all(
                _is_blank(value)
                for value in row_values.values()
            ):
                continue

            formulas = [
                header
                for header, index in header_indexes.items()
                if cells[index].data_type == "f"
            ]

            if formulas:
                errors.append(
                    f"Row {row_number}: formulas are not supported "
                    f"in columns {', '.join(formulas)}."
                )
                continue

            try:
                parsed_row = _parse_row(
                    row_values=row_values,
                    source_file=path.name,
                    source_sheet=worksheet.title,
                    row_number=row_number,
                )

                parsed_rows.append(parsed_row)

            except (ValueError, TypeError) as exc:
                errors.append(
                    f"Row {row_number}: {exc}"
                )

        if errors:
            raise AGIWorkbookValidationError(errors)

        return ParsedWorkbook(
            source_file=path.name,
            source_sheet=worksheet.title,
            rows=tuple(parsed_rows),
        )

    finally:
        workbook.close()
