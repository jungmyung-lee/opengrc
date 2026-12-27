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
| Data checks | data_uploads, data_check_runs, data_check_run_inputs, flagged_records | Admin/PM/Auditor, project scoped |
| Evidence | evidence, samples, actions | Authorized parent sample or action; protected file operations |
| Issues | issues, control_tests, actions | Project scoped; Business User only permitted related issue information |
| Actions | actions, action_comments, evidence, reminders | Reviewer scope or assigned Business User actions |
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
| Remediation action review | Yes | — | Yes | Read-only | Own assigned actions only |
| Report export | Yes | Yes | Yes | Yes | — |
| AI run log / history | Yes | Yes | Yes | — | — |

This is a frontend visibility guide only. Django `can()` remains the security boundary.
