"""Names shared by the CSV data contracts, the checks and (later) the models.

The values match the enums in ``docs/erd.dbml`` (``dataset_type`` and ``check_type``).
"""

from enum import StrEnum


class Dataset(StrEnum):
    PAYMENTS = "payments"
    VENDORS = "vendors"
    HR_EMPLOYEES = "hr_employees"
    SYSTEM_ACCESS = "system_access"
    INVOICES = "invoices"
    PURCHASE_ORDERS = "purchase_orders"


class CheckType(StrEnum):
    DUPLICATE_PAYMENTS = "duplicate_payments"
    UNKNOWN_VENDORS = "unknown_vendors"
    SAME_PERSON_ENTRY_APPROVAL = "same_person_entry_approval"
    PAID_BEFORE_APPROVED = "paid_before_approved"
    SPLIT_PURCHASES = "split_purchases"
    LEAVERS_ACTIVE_ACCESS = "leavers_active_access"


class ColumnType(StrEnum):
    TEXT = "text"
    DATE = "date"
    DECIMAL = "decimal"
    CHOICE = "choice"
