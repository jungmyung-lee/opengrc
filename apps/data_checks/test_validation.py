"""CSV validation: what is accepted, what is rejected, and that nothing ever crashes."""

import random
from datetime import date
from decimal import Decimal

import pytest

from apps.data_checks import validation
from apps.data_checks.enums import Dataset
from apps.data_checks.schemas import DATASET_SPECS, REQUIRED_DATASETS
from apps.data_checks.templates import template_csv, template_filename
from apps.data_checks.validation import MAX_REPORTED_ISSUES, validate_csv

PAYMENT_HEADER = (
    "payment_id,vendor_id,invoice_ref,amount,entered_by,entered_date,"
    "approved_by,approved_date,paid_date"
)
PAYMENT_ROW = "PAY-1,V-001,INV-1,100.50,E-1,2026-01-05,E-2,2026-01-06,2026-01-09"


def payments(*rows: str, header: str = PAYMENT_HEADER, newline: str = "\n") -> bytes:
    return newline.join([header, *rows]).encode("utf-8")


def codes(result) -> list[str]:
    return [issue.code for issue in result.issues]


# What is accepted --------------------------------------------------------------------------


def test_valid_file_is_parsed_into_typed_values():
    result = validate_csv(payments(PAYMENT_ROW), Dataset.PAYMENTS)

    assert result.ok and result.issue_count == 0
    assert result.row_count == 1
    row = result.rows[0]
    assert row.number == 2  # the header is row 1
    assert row.data["amount"] == Decimal("100.50")
    assert row.data["entered_date"] == date(2026, 1, 5)
    assert row.data["approved_by"] == "E-2"


def test_blank_values_are_accepted_where_the_contract_allows_them():
    result = validate_csv(payments("PAY-1,V-001,INV-1,100,E-1,2026-01-05,,,"), Dataset.PAYMENTS)

    assert result.ok
    data = result.rows[0].data
    assert data["approved_by"] is None
    assert data["approved_date"] is None
    assert data["paid_date"] is None


def test_header_is_compared_ignoring_case_spaces_and_bom():
    header = "\ufeff Payment_ID , VENDOR_ID,invoice_ref ,Amount,entered_by,entered_date,"
    header += "approved_by,approved_date,paid_date"
    content = ("\ufeff" + header.lstrip("\ufeff") + "\n" + PAYMENT_ROW).encode("utf-8")

    assert validate_csv(content, Dataset.PAYMENTS).ok


def test_utf8_bom_written_by_excel_is_accepted():
    content = b"\xef\xbb\xbf" + payments(PAYMENT_ROW)

    assert validate_csv(content, Dataset.PAYMENTS).ok


def test_extra_columns_and_other_column_order_are_accepted():
    header = "notes,paid_date,approved_date,approved_by,entered_date,entered_by,amount,"
    header += "invoice_ref,vendor_id,payment_id,region"
    row = "hello,2026-01-09,2026-01-06,E-2,2026-01-05,E-1,100.50,INV-1,V-001,PAY-1,EMEA"

    result = validate_csv(payments(row, header=header), Dataset.PAYMENTS)

    assert result.ok
    assert result.rows[0].data["payment_id"] == "PAY-1"
    assert "notes" not in result.rows[0].data
    assert result.ignored_columns == ["notes", "region"]


def test_crlf_line_endings_quoted_commas_and_blank_lines():
    content = payments(
        '"PAY-1","V-001","INV-1, rev 2",100.50,E-1,2026-01-05,E-2,2026-01-06,2026-01-09',
        "",
        PAYMENT_ROW.replace("PAY-1", "PAY-2"),
        newline="\r\n",
    )

    result = validate_csv(content, Dataset.PAYMENTS)

    assert result.ok
    assert result.rows[0].data["invoice_ref"] == "INV-1, rev 2"
    assert [row.number for row in result.rows] == [2, 4]  # the blank line 3 still counts


def test_choice_columns_ignore_letter_case():
    result = validate_csv(b"vendor_id,vendor_name,status\nV-1,Acme,ACTIVE\n", Dataset.VENDORS)

    assert result.ok
    assert result.rows[0].data["status"] == "active"


def test_negative_and_zero_amounts_are_valid_numbers():
    rows = [PAYMENT_ROW.replace("100.50", "-25.00"), PAYMENT_ROW.replace("100.50", "0")]

    assert validate_csv(payments(*rows), Dataset.PAYMENTS).ok


@pytest.mark.parametrize("dataset", list(DATASET_SPECS))
def test_every_template_passes_its_own_validation(dataset):
    result = validate_csv(template_csv(dataset).encode("utf-8"), dataset)

    assert result.ok, result.issues
    assert result.row_count == 1
    assert template_filename(dataset) == f"{dataset.value}.csv"


def test_four_files_are_required_and_two_are_optional():
    assert set(REQUIRED_DATASETS) == {
        Dataset.PAYMENTS,
        Dataset.VENDORS,
        Dataset.HR_EMPLOYEES,
        Dataset.SYSTEM_ACCESS,
    }
    assert not DATASET_SPECS[Dataset.INVOICES].required
    assert not DATASET_SPECS[Dataset.PURCHASE_ORDERS].required


# What is rejected --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "empty_file"),
        (b"  \n\n \r\n", "empty_file"),
        (PAYMENT_HEADER.encode(), "no_data_rows"),
        (PAYMENT_HEADER.encode() + b"\n\n,,,,,,,,\n", "no_data_rows"),
        (b"\x00\x01\x02PK\x03\x04binary", "not_text"),
        ("vendor,naïve\n".encode("latin-1"), "bad_encoding"),
        (b"payment_id,vendor_id\nP1,V1\n", "missing_columns"),
        (b"just one line", "missing_columns"),
    ],
)
def test_unusable_files_are_rejected_with_one_clear_issue(content, code):
    result = validate_csv(content, Dataset.PAYMENTS)

    assert not result.ok
    assert result.rows == []
    assert codes(result) == [code]
    assert result.issues[0].message


def test_missing_columns_are_all_listed():
    result = validate_csv(b"payment_id,vendor_id\nP1,V1\n", Dataset.PAYMENTS)

    message = result.issues[0].message
    for name in ("invoice_ref", "amount", "entered_by", "paid_date"):
        assert name in message
    assert result.issues[0].row == 1


def test_semicolon_separated_file_gets_a_hint():
    content = (
        PAYMENT_HEADER.replace(",", ";").encode() + b"\n" + PAYMENT_ROW.replace(",", ";").encode()
    )

    result = validate_csv(content, Dataset.PAYMENTS)

    assert codes(result) == ["missing_columns"]
    assert "semicolons" in result.issues[0].message


def test_duplicate_header_names_are_rejected():
    header = PAYMENT_HEADER + ",AMOUNT"

    result = validate_csv(payments(PAYMENT_ROW + ",1", header=header), Dataset.PAYMENTS)

    assert "duplicate_column" in codes(result)


def test_header_problems_point_at_the_real_header_row():
    result = validate_csv(b"\n\npayment_id,vendor_id\nP1,V1\n", Dataset.PAYMENTS)

    assert result.issues[0].row == 3


def test_file_larger_than_the_limit_is_rejected_before_parsing(monkeypatch):
    monkeypatch.setattr(validation, "MAX_UPLOAD_BYTES", 100)

    result = validate_csv(payments(*[PAYMENT_ROW] * 5), Dataset.PAYMENTS)

    assert codes(result) == ["file_too_large"]


def test_too_many_rows_is_rejected(monkeypatch):
    monkeypatch.setattr(validation, "MAX_DATA_ROWS", 3)

    result = validate_csv(payments(*[PAYMENT_ROW] * 4), Dataset.PAYMENTS)

    assert codes(result) == ["too_many_rows"]
    assert result.rows == []


@pytest.mark.parametrize(
    ("replacement", "column"),
    [
        (("2026-01-05", "2026-13-45"), "entered_date"),
        (("2026-01-05", "2026/01/05"), "entered_date"),
        (("2026-01-05", "20260105"), "entered_date"),
        (("2026-01-05", "05-01-2026"), "entered_date"),
        (("2026-01-05", "2026-02-30"), "entered_date"),
        (("100.50", '"1,250.00"'), "amount"),
        (("100.50", "abc"), "amount"),
        (("100.50", "NaN"), "amount"),
        (("100.50", "1e5"), "amount"),
        (("100.50", "$100"), "amount"),
        (("PAY-1", ""), "payment_id"),
    ],
)
def test_invalid_values_are_reported_with_row_and_column(replacement, column):
    old, new = replacement
    row = PAYMENT_ROW.replace(old, new, 1)

    result = validate_csv(payments(PAYMENT_ROW, row), Dataset.PAYMENTS)

    assert not result.ok
    assert result.rows == []  # a rejected file is never partly kept
    issue = result.issues[0]
    assert issue.row == 3
    assert issue.column == column
    assert "Row 3" in issue.message


def test_unknown_choice_value_lists_the_allowed_values():
    result = validate_csv(b"vendor_id,vendor_name,status\nV-1,Acme,pending\n", Dataset.VENDORS)

    assert codes(result) == ["invalid_value"]
    assert "active, inactive" in result.issues[0].message


def test_unquoted_comma_in_a_number_shifts_the_columns_and_is_reported():
    result = validate_csv(payments(PAYMENT_ROW.replace("100.50", "1,250.00")), Dataset.PAYMENTS)

    assert codes(result) == ["row_length"]


def test_thousands_separator_in_quotes_gets_a_hint():
    row = PAYMENT_ROW.replace("100.50", '"1,250.00"')

    result = validate_csv(payments(row), Dataset.PAYMENTS)

    assert "thousands separators" in result.issues[0].message


def test_row_with_the_wrong_number_of_values_is_reported():
    result = validate_csv(payments(PAYMENT_ROW + ",extra"), Dataset.PAYMENTS)

    assert codes(result) == ["row_length"]
    assert result.issues[0].row == 2


def test_only_the_first_twenty_problems_are_listed_but_all_are_counted():
    bad = PAYMENT_ROW.replace("100.50", "oops")

    result = validate_csv(payments(*[bad] * 50), Dataset.PAYMENTS)

    assert len(result.issues) == MAX_REPORTED_ISSUES == 20
    assert result.issue_count == 50
    assert result.issues[-1].row == 21
    assert result.rows == []


def test_unclosed_quote_does_not_crash():
    result = validate_csv(payments('PAY-1,"V-001,INV-1,100,E-1,2026-01-05,,,'), Dataset.PAYMENTS)

    assert not result.ok


def test_oversized_field_does_not_crash():
    result = validate_csv(
        payments("PAY-1," + "x" * 300_000 + ",INV,1,E,2026-01-01,,,"), Dataset.PAYMENTS
    )

    assert not result.ok


def test_unknown_dataset_name_is_a_programming_error():
    with pytest.raises(ValueError, match="Unknown dataset"):
        validate_csv(b"a\n1\n", "salaries")


@pytest.mark.parametrize("dataset", list(DATASET_SPECS))
def test_random_garbage_never_raises(dataset):
    rng = random.Random(7)
    samples = [bytes(rng.randrange(256) for _ in range(rng.randrange(0, 400))) for _ in range(150)]
    samples += [b'"' * 5, b",,,,\n,,,,\n", b"\xff\xfe", b"a,b\n1", "한글,헤더\n값,값\n".encode()]

    for content in samples:
        result = validate_csv(content, dataset)
        assert result.issue_count > 0
        assert result.rows == []
        assert len(result.issues) <= MAX_REPORTED_ISSUES
