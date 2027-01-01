"""Validate and parse an uploaded CSV against a dataset contract (ADR 0001 D7).

``validate_csv`` never raises for a bad file: every problem becomes an ``Issue``. A file with any
problem is rejected as a whole (``rows`` stays empty, nothing is partly accepted) and only the
first ``MAX_REPORTED_ISSUES`` problems are listed, with the total count.

Row numbers follow a spreadsheet: the header is row 1 and the first data row is row 2. Blank lines
count as rows, so the numbers match what the person sees in Excel.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from apps.data_checks.enums import ColumnType, Dataset
from apps.data_checks.schemas import Column, DatasetSpec, get_spec

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_DATA_ROWS = 50_000
MAX_REPORTED_ISSUES = 20

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DECIMAL_RE = re.compile(r"^-?\d{1,15}(\.\d{1,6})?$")
_DELIMITER_HINTS = {";": "semicolons", "\t": "tabs", "|": "pipes"}


@dataclass(frozen=True)
class Issue:
    """One validation problem. ``row`` is ``None`` for problems with the whole file or header."""

    code: str
    message: str
    row: int | None = None
    column: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "row": self.row,
            "column": self.column,
        }


@dataclass(frozen=True)
class ParsedRow:
    """A validated data row. ``data`` holds the typed values of the dataset columns only."""

    number: int
    data: dict[str, Any]


@dataclass
class ValidationResult:
    dataset: Dataset
    rows: list[ParsedRow] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    issue_count: int = 0
    row_count: int = 0
    ignored_columns: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.issue_count == 0

    def issues_as_dicts(self) -> list[dict[str, Any]]:
        return [issue.as_dict() for issue in self.issues]


class _Collector:
    """Counts every problem but keeps only the first ``MAX_REPORTED_ISSUES``."""

    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.count = 0

    def add(
        self, code: str, message: str, *, row: int | None = None, column: str | None = None
    ) -> None:
        self.count += 1
        if len(self.issues) < MAX_REPORTED_ISSUES:
            self.issues.append(Issue(code, message, row, column))


def normalize_header(name: str) -> str:
    return name.lstrip("\ufeff").strip().casefold()


def validate_csv(content: bytes, dataset: Dataset | str) -> ValidationResult:
    """Validate ``content`` against the contract of ``dataset``."""
    spec = get_spec(dataset)
    result = ValidationResult(dataset=spec.dataset)
    collector = _Collector()

    text = _decode(content, collector)
    if text is not None:
        _parse(text, spec, result, collector)

    result.issues = collector.issues
    result.issue_count = collector.count
    if collector.count:
        result.rows = []
    return result


def _decode(content: bytes, collector: _Collector) -> str | None:
    if len(content) > MAX_UPLOAD_BYTES:
        megabytes = len(content) / (1024 * 1024)
        limit = MAX_UPLOAD_BYTES // (1024 * 1024)
        collector.add("file_too_large", f"The file is {megabytes:.1f} MB; the limit is {limit} MB.")
        return None
    if not content.strip():
        collector.add("empty_file", "The file is empty.")
        return None
    if b"\x00" in content:
        collector.add(
            "not_text",
            "The file is not a text CSV (it contains binary data). If it is an Excel file, "
            "use Save As and choose CSV UTF-8.",
        )
        return None
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        collector.add(
            "bad_encoding",
            "The file is not valid UTF-8 text. In Excel use Save As and choose CSV UTF-8.",
        )
        return None


def _parse(text: str, spec: DatasetSpec, result: ValidationResult, collector: _Collector) -> None:
    records = _numbered_records(csv.reader(io.StringIO(text, newline="")), collector)

    # The header is the first record that is not blank.
    header: list[str] | None = None
    header_number = 1
    for number, record in records:
        if any(cell.strip() for cell in record):
            header, header_number = record, number
            break
    if header is None:
        if collector.count == 0:
            collector.add("empty_file", "The file has no header row.")
        return

    positions = _read_header(header, header_number, spec, result, collector)
    if positions is None:
        return

    count = 0
    for number, record in records:
        if not any(cell.strip() for cell in record):
            continue
        count += 1
        if count > MAX_DATA_ROWS:
            collector.add("too_many_rows", f"The file has more than {MAX_DATA_ROWS:,} data rows.")
            return
        parsed = _parse_row(number, record, header, positions, spec, collector)
        if parsed is not None:
            result.rows.append(parsed)

    result.row_count = count
    if count == 0 and collector.count == 0:
        collector.add("no_data_rows", "The file has a header but no data rows.")


def _numbered_records(reader, collector: _Collector):
    """Yield ``(row_number, cells)``; a CSV syntax error becomes one issue and ends the file."""
    number = 0
    while True:
        try:
            record = next(reader)
        except StopIteration:
            return
        except csv.Error as error:
            collector.add("bad_csv", f"The file is not a valid CSV: {error}.")
            return
        number += 1
        yield number, record


def _scan_header(
    header: list[str], header_number: int, spec: DatasetSpec, collector: _Collector
) -> tuple[dict[str, int], list[str], bool]:
    """Find the known columns and the ignored ones; report columns that repeat."""
    positions: dict[str, int] = {}
    seen: set[str] = set()
    ignored: list[str] = []
    repeated = False

    for position, raw in enumerate(header):
        name = normalize_header(raw)
        if not name:
            continue
        if name in seen:
            collector.add(
                "duplicate_column",
                f"The column {raw.strip()!r} appears more than once in the header.",
                row=header_number,
                column=name,
            )
            repeated = True
            continue
        seen.add(name)
        if name in spec.column_names:
            positions[name] = position
        else:
            ignored.append(raw.strip())
    return positions, ignored, repeated


def _report_missing_columns(
    header: list[str],
    header_number: int,
    missing: list[str],
    collector: _Collector,
) -> None:
    message = f"Missing required column(s): {', '.join(missing)}."
    if len(header) == 1:
        hint = _delimiter_hint(header[0])
        if hint:
            message += f" The header looks like it is separated by {hint}; use commas."
    collector.add("missing_columns", message, row=header_number)


def _read_header(
    header: list[str],
    header_number: int,
    spec: DatasetSpec,
    result: ValidationResult,
    collector: _Collector,
) -> dict[str, int] | None:
    """Return ``{column name: position}`` of the dataset columns, or ``None`` if unusable."""
    positions, ignored, problem = _scan_header(header, header_number, spec, collector)

    missing = [name for name in spec.column_names if name not in positions]
    if missing:
        _report_missing_columns(header, header_number, missing, collector)
        problem = True

    if problem:
        return None
    result.ignored_columns = ignored
    return positions


def _delimiter_hint(header_cell: str) -> str | None:
    for delimiter, label in _DELIMITER_HINTS.items():
        if delimiter in header_cell:
            return label
    return None


def _parse_row(
    number: int,
    record: list[str],
    header: list[str],
    positions: dict[str, int],
    spec: DatasetSpec,
    collector: _Collector,
) -> ParsedRow | None:
    if len(record) != len(header):
        collector.add(
            "row_length",
            f"Row {number} has {len(record)} value(s) but the header has {len(header)} columns.",
            row=number,
        )
        return None

    # Only the dataset columns are parsed; extra columns are ignored.
    data: dict[str, Any] = {}
    valid = True
    for name, position in positions.items():
        column = spec.column(name)
        value, error = _convert(record[position].strip(), column)
        if error:
            collector.add("invalid_value", f"Row {number}: {name} {error}", row=number, column=name)
            valid = False
        else:
            data[name] = value
    return ParsedRow(number, data) if valid else None


def _convert(value: str, column: Column) -> tuple[Any, str | None]:
    """Return ``(typed value, None)`` or ``(None, problem description)``."""
    if not value:
        if column.blank_ok:
            return None, None
        return None, "must not be empty."

    if column.kind is ColumnType.TEXT:
        return value, None

    if column.kind is ColumnType.CHOICE:
        lowered = value.casefold()
        if lowered in column.choices:
            return lowered, None
        allowed = ", ".join(column.choices)
        return None, f"has the value {value!r}; allowed values are: {allowed}."

    if column.kind is ColumnType.DATE:
        if not _DATE_RE.match(value):
            return None, f"has the value {value!r}; use the format YYYY-MM-DD."
        try:
            return date.fromisoformat(value), None
        except ValueError:
            return None, f"has the value {value!r}, which is not a real date."

    if column.kind is ColumnType.DECIMAL:
        if not _DECIMAL_RE.match(value):
            hint = " (no thousands separators)" if "," in value else ""
            return None, f"has the value {value!r}; use a plain number such as 1250.00{hint}."
        try:
            return Decimal(value), None
        except InvalidOperation:  # pragma: no cover - the regex already rules this out
            return None, f"has the value {value!r}, which is not a number."

    raise ValueError(f"Unsupported column type: {column.kind}")  # pragma: no cover
