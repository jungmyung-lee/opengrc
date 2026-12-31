"""Downloadable CSV templates: the header of a dataset plus one example row.

The example row is valid, so a template uploaded as it is passes validation.
"""

import csv
import io

from apps.data_checks.enums import Dataset
from apps.data_checks.schemas import get_spec


def template_filename(dataset: Dataset | str) -> str:
    return get_spec(dataset).filename


def template_csv(dataset: Dataset | str) -> str:
    spec = get_spec(dataset)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(spec.column_names)
    writer.writerow([column.example for column in spec.columns])
    return buffer.getvalue()
