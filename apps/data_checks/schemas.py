"""CSV data contracts for the six rule-based checks (ADR 0001, section 3).

Four files are required (payments, vendors, HR employees, system access). Invoices and purchase
orders are optional and no check needs them. We define the schemas ourselves; there is no
automatic column mapping and no support for arbitrary layouts.

Rules that apply to every file (ADR 0001 D7):

* header names are compared after trimming spaces, ignoring case and a leading BOM;
* a file with all required columns is accepted even with extra columns or another column order,
  and the extra columns are ignored;
* a value in a column that is not listed in ``blank_ok`` must not be empty;
* dates are ISO ``YYYY-MM-DD``; amounts are plain decimal numbers (no thousands separator);
* choice columns accept the listed values in any letter case.

Our choices (not in the brief): the allowed values of the three status columns.
"""

from dataclasses import dataclass

from apps.data_checks.enums import ColumnType, Dataset

VENDOR_STATUSES = ("active", "inactive")
EMPLOYMENT_STATUSES = ("active", "inactive", "leaver")
ACCESS_STATUSES = ("active", "disabled")


@dataclass(frozen=True)
class Column:
    name: str
    kind: ColumnType = ColumnType.TEXT
    blank_ok: bool = False
    choices: tuple[str, ...] = ()
    example: str = ""
    help: str = ""


@dataclass(frozen=True)
class DatasetSpec:
    dataset: Dataset
    label: str
    required: bool
    key_column: str
    columns: tuple[Column, ...]

    @property
    def filename(self) -> str:
        return f"{self.dataset.value}.csv"

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(column.name for column in self.columns)

    def column(self, name: str) -> Column:
        for column in self.columns:
            if column.name == name:
                return column
        raise KeyError(name)


def _text(name: str, example: str, *, blank_ok: bool = False, help: str = "") -> Column:
    return Column(name, ColumnType.TEXT, blank_ok, example=example, help=help)


def _date(name: str, example: str, *, blank_ok: bool = False, help: str = "") -> Column:
    return Column(name, ColumnType.DATE, blank_ok, example=example, help=help)


def _amount(name: str, example: str) -> Column:
    return Column(name, ColumnType.DECIMAL, False, example=example)


def _choice(name: str, choices: tuple[str, ...], example: str) -> Column:
    return Column(name, ColumnType.CHOICE, False, choices=choices, example=example)


DATASET_SPECS: dict[Dataset, DatasetSpec] = {
    Dataset.PAYMENTS: DatasetSpec(
        dataset=Dataset.PAYMENTS,
        label="Payments",
        required=True,
        key_column="payment_id",
        columns=(
            _text("payment_id", "PAY-0001"),
            _text("vendor_id", "V-001"),
            _text("invoice_ref", "INV-1001"),
            _amount("amount", "1250.00"),
            _text("entered_by", "E-0001", help="employee_id of the person who entered it"),
            _date("entered_date", "2026-01-05"),
            _text("approved_by", "E-0002", blank_ok=True, help="employee_id of the approver"),
            _date("approved_date", "2026-01-06", blank_ok=True),
            _date("paid_date", "2026-01-09", blank_ok=True),
        ),
    ),
    Dataset.VENDORS: DatasetSpec(
        dataset=Dataset.VENDORS,
        label="Vendors",
        required=True,
        key_column="vendor_id",
        columns=(
            _text("vendor_id", "V-001"),
            _text("vendor_name", "Harbor Steel Ltd."),
            _choice("status", VENDOR_STATUSES, "active"),
        ),
    ),
    Dataset.HR_EMPLOYEES: DatasetSpec(
        dataset=Dataset.HR_EMPLOYEES,
        label="HR employees",
        required=True,
        key_column="employee_id",
        columns=(
            _text("employee_id", "E-0001"),
            _text("full_name", "Dana Whitfield"),
            _text("department", "Accounts Payable"),
            _choice("employment_status", EMPLOYMENT_STATUSES, "active"),
            _date("termination_date", "2026-06-30", blank_ok=True),
        ),
    ),
    Dataset.SYSTEM_ACCESS: DatasetSpec(
        dataset=Dataset.SYSTEM_ACCESS,
        label="System access",
        required=True,
        key_column="account_id",
        columns=(
            _text("account_id", "A-00001"),
            _text("employee_id", "E-0001"),
            _text("system", "ERP"),
            _choice("access_status", ACCESS_STATUSES, "active"),
            _date("last_login_date", "2026-08-14", blank_ok=True),
        ),
    ),
    Dataset.INVOICES: DatasetSpec(
        dataset=Dataset.INVOICES,
        label="Invoices (optional)",
        required=False,
        key_column="invoice_ref",
        columns=(
            _text("invoice_ref", "INV-1001"),
            _text("vendor_id", "V-001"),
            _amount("amount", "1250.00"),
            _date("invoice_date", "2026-01-03"),
        ),
    ),
    Dataset.PURCHASE_ORDERS: DatasetSpec(
        dataset=Dataset.PURCHASE_ORDERS,
        label="Purchase orders (optional)",
        required=False,
        key_column="po_number",
        columns=(
            _text("po_number", "PO-2001"),
            _text("vendor_id", "V-001"),
            _amount("amount", "1250.00"),
            _date("po_date", "2026-01-02"),
        ),
    ),
}

REQUIRED_DATASETS: tuple[Dataset, ...] = tuple(
    dataset for dataset, spec in DATASET_SPECS.items() if spec.required
)


def get_spec(dataset: Dataset | str) -> DatasetSpec:
    """Return the spec of a dataset; raise ``ValueError`` for an unknown dataset name."""
    try:
        return DATASET_SPECS[Dataset(dataset)]
    except ValueError:
        raise ValueError(f"Unknown dataset: {dataset!r}") from None
