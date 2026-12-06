
from datetime import date
from pathlib import Path

import pytest
from openpyxl import Workbook

from app.services.agi_excel_importer import (
    AGIWorkbookValidationError,
    EXPECTED_HEADERS,
    parse_agi_workbook,
)

def make_valid_row():
    """Return one valid sample transaction using the original headers."""
    return {
        "Org From": "AGI",
        "Sub Inventory From": "Stores",
        "Transaction Type": "Inventory Adjustment",
        "Sale Order": None,
        "PO #": None,
        "Item Code": "ITM-001",
        "Description": "Chemical Item A",
        "Job": None,
        "Lot#": None,
        "Locator": None,
        "To Locator": None,
        "Transaction Date": "05-Nov-25",
        "Transaction": -15,
        "UOM": "KG",
        "Org TO": None,
        "Sub Inventory": None,
        "Request NO": None,
        "Rate": 620,
        "Valuation": -9300,
        "Requested by": None,
        "Created By": None,
        "Issued By": None,
        "Created On": None,
        "Department": None,
        "Gate Pass": None,
        "Item category": None,
        "Machine New Tag Number": None,
        "comments": None,
    }


def create_workbook(
    path: Path,
    headers=None,
    rows=None,
):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Anonymized Data"

    headers = headers or list(EXPECTED_HEADERS)
    rows = rows or [make_valid_row()]

    worksheet.append(headers)

    for row in rows:   
        worksheet.append([
            row.get(header)
            for header in headers
        ])

    workbook.save(path)
    workbook.close()

    return path


def test_sample_workbook_parses_all_seven_rows():
    project_root = Path(__file__).resolve().parents[2]
    sample_path = (
        project_root
        / "sample-data"
        / "inventory_sample_data.xlsx"
    )

    assert sample_path.is_file()

    result = parse_agi_workbook(sample_path)

    assert result.source_file == "inventory_sample_data.xlsx"
    assert result.source_sheet == "Anonymized Data"
    assert len(result.rows) == 7

    for row in result.rows:
        assert len(row.raw_source_data) == 28
        assert set(row.raw_source_data) == set(EXPECTED_HEADERS)


def test_original_source_values_are_preserved(tmp_path):
    path = create_workbook(
        tmp_path / "source.xlsx"
    )

    result = parse_agi_workbook(path)
    row = result.rows[0]

    assert row.raw_source_data["Transaction"] == -15
    assert row.raw_source_data["Transaction Type"] == (
        "Inventory Adjustment"
    )
    assert row.raw_source_data["Item Code"] == "ITM-001"


def test_blank_cells_remain_none(tmp_path):
    path = create_workbook(
        tmp_path / "blank_cells.xlsx"
    )

    result = parse_agi_workbook(path)
    row = result.rows[0]

    assert row.raw_source_data["Sale Order"] is None
    assert row.raw_source_data["PO #"] is None
    assert row.values["sale_order"] is None
    assert row.values["po_number"] is None
    assert row.values["created_on"] is None


def test_negative_adjustment_is_not_reclassified(tmp_path):
    path = create_workbook(
        tmp_path / "adjustment.xlsx"
    )

    result = parse_agi_workbook(path)
    row = result.rows[0]

    assert row.values["transaction_quantity"] == -15
    assert row.values["transaction_type"] == "Inventory Adjustment"


def test_reordered_excel_columns_are_supported(tmp_path):
    headers = list(reversed(EXPECTED_HEADERS))

    path = create_workbook(
        tmp_path / "reordered.xlsx",
        headers=headers,
    )

    result = parse_agi_workbook(path)
    row = result.rows[0]

    assert row.values["item_code"] == "ITM-001"
    assert row.values["transaction_quantity"] == -15
    assert row.values["uom"] == "KG"
    assert row.raw_source_data["Rate"] == 620


def test_missing_header_is_rejected(tmp_path):
    headers = [
        header
        for header in EXPECTED_HEADERS
        if header != "comments"
    ]

    path = create_workbook(
        tmp_path / "missing_header.xlsx",
        headers=headers,
    )

    with pytest.raises(AGIWorkbookValidationError) as exc:
        parse_agi_workbook(path)

    assert "comments" in str(exc.value)


def test_invalid_date_is_rejected(tmp_path):
    row = make_valid_row()
    row["Transaction Date"] = "not-a-date"

    path = create_workbook(
        tmp_path / "invalid_date.xlsx",
        rows=[row],
    )

    with pytest.raises(AGIWorkbookValidationError) as exc:
        parse_agi_workbook(path)

    assert "Transaction Date" in str(exc.value)


def test_invalid_numeric_value_is_rejected(tmp_path):
    row = make_valid_row()
    row["Transaction"] = "not-a-number"

    path = create_workbook(
        tmp_path / "invalid_quantity.xlsx",
        rows=[row],
    )

    with pytest.raises(AGIWorkbookValidationError) as exc:
        parse_agi_workbook(path)

    assert "Transaction" in str(exc.value)


def test_formula_cells_are_rejected(tmp_path):
    row = make_valid_row()
    row["Transaction"] = "=10+5"

    path = create_workbook(
        tmp_path / "formula.xlsx",
        rows=[row],
    )

    with pytest.raises(AGIWorkbookValidationError) as exc:
        parse_agi_workbook(path)

    assert "formulas are not supported" in str(exc.value)


def test_invalid_row_prevents_partial_result(tmp_path):
    valid_row = make_valid_row()

    invalid_row = make_valid_row()
    invalid_row["Transaction Date"] = "invalid-date"

    path = create_workbook(
        tmp_path / "mixed_rows.xlsx",
        rows=[valid_row, invalid_row],
    )

    with pytest.raises(AGIWorkbookValidationError):
        parse_agi_workbook(path)


def test_transaction_date_is_parsed_as_date(tmp_path):
    path = create_workbook(
        tmp_path / "date.xlsx"
    )

    result = parse_agi_workbook(path)
    row = result.rows[0]

    assert row.values["transaction_date"] == date(2025, 11, 5)


def test_data_under_a_blank_header_is_rejected(tmp_path):
    """Data in a column with no header must not be silently dropped."""
    from openpyxl import load_workbook

    path = create_workbook(tmp_path / "blank_header.xlsx")

    workbook = load_workbook(path)
    worksheet = workbook.active
    worksheet.cell(
        row=2,
        column=len(EXPECTED_HEADERS) + 1,
        value="orphan value",
    )
    workbook.save(path)
    workbook.close()

    with pytest.raises(AGIWorkbookValidationError) as exc:
        parse_agi_workbook(path)

    assert "no header" in str(exc.value)
