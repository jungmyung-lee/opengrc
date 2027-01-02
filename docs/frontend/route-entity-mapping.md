# Route-to-entity mapping (proposed)

These are frontend destinations, not registered Django routes. Project-specific destinations require a project visible to the active membership. All access must be enforced by Django.

| Destination | Backend entities | Scope |
|---|---|---|
| Dashboard | projects, control_tests, issues, actions, reports, ai_runs, history | Accessible projects, except Business User receives assigned remediation only |
| My Work | control_tests, issues, actions, sign-offs, reminders | Membership assignments and server permissions |
| Projects | projects, project_types, project_assignments | Organization projects for Admin; assigned projects for PM/Auditor/Viewer |
| Project overview/objectives | projects, objectives | Accessible project |
| Risk and Control Matrix | objectives, risks, controls, risk_controls, control_tests | Accessible project; dynamic labels and rank scales from project type |
| Control testing | control_tests, test_signoffs, samples, evidence | Accessible project and operation permission |
| Data checks | data_uploads, data_check_runs, data_check_run_inputs, flagged_records | Upload and run: Admin/PM/Auditor; read-only for Viewer; project scoped |
| Evidence | evidence, samples, actions | Authorized parent sample or action; protected file operations |
| Issues | issues, issue_comments, control_tests, actions | Project scoped; Business User sees assigned issues and, inside an assigned action, only a limited `issue_summary` (title, description, recommendation) |
| Actions | actions, action_comments, evidence, reminders | Reviewer scope or assigned Business User actions; the detail shows `latest_rejection_reason` to everyone who may view the action (ADR 0001 D4.4) |
| Reports | reports, report_summary suggestions | Accessible project and authorized export permission |
| AI suggestions / run log | ai_runs, ai_suggestions | Role and project scoped; output untrusted plain text |
| Organization / members | organizations, memberships, membership_status_events, project_assignments | Admin only, subject to last-active-admin and rehire rules |
| Audit history | django-simple-history records | Authorized organization/project scope; read-only |

## Role-to-feature summary

| Feature | Admin | Project Manager | Auditor | Viewer | Business User |
|---|---:|---:|---:|---:|---:|
| Organization/member/settings | Manage | — | — | — | — |
| Projects and audit records | Org-wide | Assigned | Assigned | Assigned read-only | — |
| Project creation/team | Yes | Yes | — | — | — |
| Objectives | Yes | Yes | — | — | — |
| Risks/controls and data checks | Yes | Yes | Yes | Read-only records | — |
| Test performance / test evidence | Yes | — | Yes | — | — |
| Issue writing | Yes | — | Yes | — | — |
| Review/sign-off | Yes, never own work | Yes | — | — | — |
| Assign issue / action owners | Yes | Yes | Yes | — | — |
| Comments on issues and actions | Yes | Yes | Yes | — | Own assigned items only |
| Remediation: update progress, submit fixes | Yes | — | — | — | Own assigned actions only |
| Remediation: verify / reject submitted fixes | Yes, never own submission | Yes | Yes | — | — |
| Remediation: close or cancel actions | Yes | Yes | — | — | — |
| Issue and action records | Yes | Yes | Yes | Read-only | Own assigned items only |
| Report export | Yes | Yes | Yes | Yes | — |
| Report summary (write, edit, accept) | Yes | Yes | — | — | — |
| AI run log / history | Yes | Yes | Yes | — | — |

This is a frontend visibility guide only. Django `can()` remains the security boundary.
