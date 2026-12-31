import type { ProjectType, Values, Rating } from "./project-types";
import { mockTypes } from "./api/mock-types";
export type Id = string;
export type Role =
    "admin" | "project_manager" | "auditor" | "viewer" | "business_user";
export type MembershipStatus = "ACTIVE" | "INACTIVE" | "LEAVER";
export type ProjectStatus = "planning" | "fieldwork" | "reporting" | "closed";
export type TestStatus =
    "draft" | "in_progress" | "submitted" | "signed_off" | "returned";
export type IssueStatus = "draft" | "open" | "in_remediation" | "closed";
export type ActionStatus =
    "open" | "submitted" | "verified" | "closed" | "rejected";
export type SuggestionState = "proposed" | "accepted" | "rejected";
export interface Organization {
    id: Id;
    name: string;
    initials: string;
}
export interface Membership {
    userId: Id;
    id: Id;
    organizationId: Id;
    name: string;
    email: string;
    role: Role;
    status: MembershipStatus;
}
export interface Project {
    id: Id;
    organizationId: Id;
    typeId: Id;
    memberIds: Id[];
    customFields: Values;
    rating?: number;
    round?: string;
    name: string;
    status: ProjectStatus;
    start: string;
    end: string;
    ownerId: Id;
    progress: number;
}
export interface Issue {
    id: Id;
    projectId: Id;
    title: string;
    severity: number;
    rating?: Rating;
    status: IssueStatus;
    assigneeId: Id;
    recommendation: string;
}
export interface Action {
    id: Id;
    issueId: Id;
    title: string;
    ownerId: Id;
    dueDate: string;
    status: ActionStatus;
}
export interface Test {
    id: Id;
    projectId: Id;
    control: string;
    status: TestStatus;
    performedById: Id;
}
export interface Suggestion {
    projectId: Id;
    id: Id;
    feature:
        | "risk_control_drafter"
        | "test_step_drafter"
        | "evidence_checker"
        | "issue_writer"
        | "action_checker"
        | "report_summary_writer"
        | "similar_past_issues";
    original: string;
    edited?: string;
    state: SuggestionState;
}
export interface Activity {
    organizationId: Id;
    projectId?: Id;
    actorId: Id;
    description: string;
    when: string;
}
export interface DemoData {
    activity: Activity[];
    organizations: Organization[];
    memberships: Membership[];
    projects: Project[];
    projectTypes: ProjectType[];
    issues: Issue[];
    actions: Action[];
    tests: Test[];
    suggestions: Suggestion[];
}
export const roleLabels: Record<Role, string> = {
    admin: "Admin",
    project_manager: "Project Manager",
    auditor: "Auditor",
    viewer: "Viewer",
    business_user: "Business User",
};
export const statusLabels: Record<string, string> = {
    planning: "Planning",
    fieldwork: "Fieldwork",
    reporting: "Reporting",
    closed: "Closed",
    draft: "Draft",
    in_progress: "In progress",
    submitted: "Submitted",
    signed_off: "Signed off",
    returned: "Returned",
    open: "Open",
    in_remediation: "In remediation",
    verified: "Verified",
    rejected: "Rejected",
    proposed: "Proposed",
    accepted: "Accepted",
    ACTIVE: "Active",
    INACTIVE: "Inactive",
    LEAVER: "Leaver",
};
export const seed: DemoData = {
    organizations: [
        { id: "org-kestrel", name: "Kestrel Supply Co.", initials: "K" },
        { id: "org-northstar", name: "Northstar Components", initials: "N" },
    ],
    memberships: [
        {
            id: "m-alex",
            userId: "u-alex",
            organizationId: "org-kestrel",
            name: "Alex Morgan",
            email: "alex@kestrel.demo",
            role: "project_manager",
            status: "ACTIVE",
        },
        {
            id: "m-jordan",
            userId: "u-jordan",
            organizationId: "org-kestrel",
            name: "Jordan Lee",
            email: "jordan@kestrel.demo",
            role: "auditor",
            status: "ACTIVE",
        },
        {
            id: "m-riley",
            userId: "u-riley",
            organizationId: "org-kestrel",
            name: "Riley Park",
            email: "riley@kestrel.demo",
            role: "business_user",
            status: "ACTIVE",
        },
        {
            id: "m-sam",
            userId: "u-sam",
            organizationId: "org-kestrel",
            name: "Sam Kim",
            email: "sam@kestrel.demo",
            role: "admin",
            status: "ACTIVE",
        },
        {
            id: "m-kai",
            userId: "u-kai",
            organizationId: "org-kestrel",
            name: "Kai Evans",
            email: "kai@kestrel.demo",
            role: "viewer",
            status: "ACTIVE",
        },
        {
            id: "m-taylor",
            userId: "u-taylor",
            organizationId: "org-kestrel",
            name: "Taylor Chen",
            email: "taylor@kestrel.demo",
            role: "viewer",
            status: "INACTIVE",
        },
        {
            id: "m-casey",
            userId: "u-casey",
            organizationId: "org-kestrel",
            name: "Casey Rivera",
            email: "casey@kestrel.demo",
            role: "auditor",
            status: "LEAVER",
        },
        {
            id: "m-alex-n",
            userId: "u-alex",
            organizationId: "org-northstar",
            name: "Alex Morgan",
            email: "alex@northstar.demo",
            role: "viewer",
            status: "ACTIVE",
        },
        {
            id: "m-nora",
            userId: "u-nora",
            organizationId: "org-northstar",
            name: "Nora Patel",
            email: "nora@northstar.demo",
            role: "admin",
            status: "ACTIVE",
        },
        {
            id: "m-owen",
            userId: "u-owen",
            organizationId: "org-northstar",
            name: "Owen Brooks",
            email: "owen@northstar.demo",
            role: "project_manager",
            status: "ACTIVE",
        },
    ],
    activity: [
        {
            organizationId: "org-kestrel",
            projectId: "p-proc",
            actorId: "m-jordan",
            description: "submitted AP-CTL-04 for sign-off",
            when: "2026-06-04T10:24:00Z",
        },
        {
            organizationId: "org-kestrel",
            projectId: "p-ap",
            actorId: "m-alex",
            description: "updated a remediation action",
            when: "2026-06-03T16:10:00Z",
        },
        {
            organizationId: "org-kestrel",
            projectId: "p-access",
            actorId: "m-sam",
            description: "updated project scope",
            when: "2026-06-02T12:00:00Z",
        },
    ],
    projectTypes: mockTypes,
    projects: [
        {
            id: "p-proc",
            memberIds: ["m-alex", "m-jordan"],
            organizationId: "org-kestrel",
            typeId: "proc",
            customFields: {},
            name: "FY26 Procurement & Payables Review",
            status: "fieldwork",
            start: "2026-03-01",
            end: "2026-06-30",
            ownerId: "m-alex",
            progress: 64,
        },
        {
            id: "p-ap",
            memberIds: ["m-alex", "m-jordan", "m-kai"],
            organizationId: "org-kestrel",
            typeId: "finance",
            customFields: {},
            name: "Accounts Payable Controls",
            status: "reporting",
            start: "2026-01-12",
            end: "2026-04-10",
            ownerId: "m-alex",
            progress: 88,
        },
        {
            id: "p-access",
            memberIds: [],
            organizationId: "org-kestrel",
            typeId: "it",
            customFields: { system: "Directory services" },
            name: "Employee Access Review",
            status: "planning",
            start: "2026-05-01",
            end: "2026-07-31",
            ownerId: "m-sam",
            progress: 18,
        },
        {
            id: "p-vendor",
            memberIds: ["m-alex"],
            organizationId: "org-kestrel",
            typeId: "vendor",
            customFields: {},
            name: "Third-party Due Diligence",
            status: "closed",
            start: "2025-10-01",
            end: "2026-01-30",
            ownerId: "m-alex",
            progress: 100,
        },
        {
            id: "p-north",
            memberIds: ["m-owen"],
            organizationId: "org-northstar",
            typeId: "operations",
            customFields: {},
            name: "Manufacturing Quality Review",
            status: "fieldwork",
            start: "2026-04-01",
            end: "2026-08-30",
            ownerId: "m-owen",
            progress: 42,
        },
    ],
    issues: [
        {
            id: "i-01",
            projectId: "p-proc",
            title: "Duplicate payment review lacks a second-person check",
            severity: 3,
            status: "in_remediation",
            assigneeId: "m-riley",
            recommendation: "Add independent review before payment release.",
        },
        {
            id: "i-02",
            projectId: "p-proc",
            title: "Vendor bank changes are not consistently evidenced",
            severity: 2,
            status: "open",
            assigneeId: "m-riley",
            recommendation:
                "Retain callback confirmation with the vendor record.",
        },
        {
            id: "i-03",
            projectId: "p-ap",
            title: "Aged invoices exceed the approval threshold",
            severity: 1,
            status: "open",
            assigneeId: "m-jordan",
            recommendation: "Review approval routing and exception monitoring.",
        },
    ],
    actions: [
        {
            id: "a-01",
            issueId: "i-01",
            title: "Add independent payment release review",
            ownerId: "m-riley",
            dueDate: "2026-06-18",
            status: "submitted",
        },
        {
            id: "a-02",
            issueId: "i-02",
            title: "Document vendor bank change callbacks",
            ownerId: "m-riley",
            dueDate: "2026-07-04",
            status: "open",
        },
        {
            id: "a-03",
            issueId: "i-03",
            title: "Update aged invoice approval workflow",
            ownerId: "m-jordan",
            dueDate: "2026-05-28",
            status: "verified",
        },
    ],
    tests: [
        {
            id: "t-01",
            projectId: "p-proc",
            control: "AP-CTL-04 · Duplicate payment review",
            status: "submitted",
            performedById: "m-jordan",
        },
        {
            id: "t-02",
            projectId: "p-proc",
            control: "PR-CTL-02 · Purchase approval limits",
            status: "in_progress",
            performedById: "m-alex",
        },
        {
            id: "t-03",
            projectId: "p-ap",
            control: "AP-CTL-01 · Invoice authorization",
            status: "signed_off",
            performedById: "m-jordan",
        },
    ],
    suggestions: [
        {
            id: "ai-01",
            projectId: "p-proc",
            feature: "risk_control_drafter",
            original:
                "Risk: Unauthorized changes to vendor bank details may result in misdirected payments.\nSuggested safeguard: Require dual approval for vendor master updates.",
            state: "proposed",
        },
        {
            id: "ai-02",
            projectId: "p-proc",
            feature: "issue_writer",
            original:
                "Condition: Three sampled invoices had approval after the payment date.\nPotential cause: Workflow routing did not block payment release.",
            state: "proposed",
        },
    ],
};
