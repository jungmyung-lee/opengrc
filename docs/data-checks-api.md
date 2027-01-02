# Data tab API (CSV uploads and the six checks)

Owner: Data. Status: implemented in `apps/data_checks/` (rules in ADR 0001, sections D5, D7 and 3).
All paths are relative to `/api/projects/<project_id>/data/` and need the session cookie. Writes need the `X-CSRFToken` header (see ADR 0002).

## Who may do what

| Action | Admin | Project Manager | Auditor | Viewer | Business User |
|---|---|---|---|---|---|
| Upload a CSV, run a check | Y | Y | Y | - | - |
| Read files, runs, flagged rows, templates | Y | Y | Y | Y | - |

* A project in another organization, or one the member is not assigned to, is `404` (Admin sees every project of their organization). The check runs before the role is looked at.
* A role without the permission gets `403`; no session gets `401`.
* Both checks run before the request body is read or its fields are checked. A member who may not make a request gets `404` or `403` even if the file is missing or the body is malformed; only a member who may make it gets a `400` for a bad request.
* A Django superuser without a membership gets `403`: the app never lets a superuser bypass the organization.

## Endpoints

| Method and path | Purpose |
|---|---|
| `GET datasets/` | The six file types with their columns (type, blank allowed, allowed values, example) and the limits. |
| `GET datasets/<dataset>/template/` | Download a template CSV (header and one valid example row). `<dataset>` is `payments`, `vendors`, `hr_employees`, `system_access`, `invoices` or `purchase_orders`. |
| `GET uploads/` | Uploads of the project, newest first, rejected ones included. |
| `POST uploads/` | Multipart form: `dataset` and `file`. `201` with the upload when accepted; `400` with `{"detail", "upload"}` when rejected (the rejected attempt is recorded, its file is not kept). |
| `GET uploads/<id>/` | One upload. |
| `GET checks/` | The six checks: label, description, files needed, default parameters, `ready`, `missing_datasets`, `last_run_id`. |
| `POST runs/` | JSON `{"check": "split_purchases", "params": {"limit": "10000", "window_days": 7}}`. `params` is optional and only the split check takes any. `201` with the run. |
| `GET runs/` | Runs, newest first. `?check=<name>` filters; an unknown name is a `400`, like on `POST runs/`. |
| `GET runs/<id>/` | One run with the files it read. |
| `GET runs/<id>/flagged/` | Flagged rows of a run, by row number: `{"count", "limit", "offset", "results"}`. `?limit=` (default 200, at most 1000) and `?offset=`. |
| `GET runs/<id>/flagged/<flagged_id>/` | One flagged row. |

Check names: `duplicate_payments`, `unknown_vendors`, `same_person_entry_approval`, `paid_before_approved`, `split_purchases`, `leavers_active_access`.

## Shapes

An upload:

```json
{
  "id": 7, "project_id": 3, "dataset": "payments", "original_name": "payments.csv",
  "status": "accepted", "row_count": 346, "sha256": "…", "issue_count": 0,
  "validation_errors": null, "ignored_columns": [],
  "uploaded_by": {"membership_id": 12, "username": "auditor1"},
  "uploaded_at": "2026-12-31T09:00:00Z"
}
```

A rejected upload has `status: "rejected"`, `row_count: null`, `issue_count` (all problems found) and `validation_errors`: the first 20 problems, each `{"code", "message", "row", "column"}` (`row` is a spreadsheet row, the header is row 1; `row` and `column` are null for a problem with the whole file). Nothing from a rejected file is kept.

A run:

```json
{
  "id": 21, "project_id": 3, "check": "split_purchases",
  "params": {"limit": "10000", "window_days": 7},
  "input_hash": "…", "flagged_count": 9,
  "inputs": [{"upload_id": 7, "dataset": "payments", "original_name": "payments.csv", "sha256": "…"}],
  "started_by": {"membership_id": 12, "username": "auditor1"},
  "started_at": "2026-12-31T09:05:00Z"
}
```

A flagged row:

```json
{
  "id": 301, "run_id": 21, "upload_id": 7, "row_number": 44, "record_key": "PAY-0043",
  "reason": "3 payments to V-012 entered by E-0031 between 2026-03-02 and 2026-03-06, each below 10,000.00, total 12,600.00.",
  "details": {"vendor_id": "V-012", "payment_ids": ["PAY-0043", "PAY-0044", "PAY-0045"]}
}
```

A flagged row is a candidate for the auditor, not a finding. `row_number` and `record_key` are what a sample points at (source `flagged`).

## Errors

Field problems are `400` with `{"<field>": ["message"]}` (the same shape as the other endpoints): a missing `file` or `dataset`, an unknown `dataset` or `check`, bad `params`, a check whose files are not uploaded yet (`check` names them), or a stored file that went missing or changed (upload it again). `403` and `404` have a `detail` message.

## Rules the code follows

* A check reads the **newest accepted upload** of each file it needs. A rejected upload never replaces an accepted one.
* A run stores its parameters, the uploads it read and `input_hash` (a hash of those files' hashes), so it can be explained later. Running again creates a new run; old runs and their flagged rows stay.
* Accepted files are kept under `media/data_uploads/<organization>/<project>/<sha256>.csv` (set `DATA_UPLOAD_ROOT` to move it). The name comes from the content hash, never from the name the user gave. There is no raw download URL.
* Limits: 5 MB and 50,000 data rows per file. Anything else (wrong header, bad date, binary file, empty file) is a rejected upload with row-level messages, never a crash.
