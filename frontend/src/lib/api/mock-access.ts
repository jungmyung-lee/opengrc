import type { Account, Permission, WorkspaceData } from "./client";
import type { Action, DemoData, Membership, Role } from "@/lib/domain";
import { ratingFor, typeFor } from "@/lib/project-types";

// ADR 0001 D3–D4, only for the synthetic adapter. Live bindings supply scoped
// records and allowed actions computed by Django.
const review: Permission[] = [
    "view_projects",
    "view_ai_run_log",
    "view_change_history",
    "manage_risks_controls",
    "verify_actions",
    "close_actions",
];
const manager: Permission[] = [
    ...review,
    "create_projects",
    "assign_project_team",
];
const grants: Record<Role, Permission[]> = {
    admin: [
        ...manager,
        "write_issues",
        "manage_memberships",
        "manage_organization_settings",
        "update_assigned_actions",
    ],
    project_manager: manager,
    auditor: [...review, "write_issues"],
    viewer: ["view_projects"],
    business_user: [],
};
const canJoin = (m: Membership) =>
    m.status === "ACTIVE" &&
    ["project_manager", "auditor", "viewer"].includes(m.role);

function nextStatus(a: Action, actor: Account, allowed: Permission[]) {
    if (a.status === "open" || a.status === "rejected") {
        if (
            allowed.includes("update_assigned_actions") ||
            (actor.role === "business_user" && a.ownerId === actor.id)
        )
            return "submitted";
    } else if (a.status === "submitted" && allowed.includes("verify_actions"))
        return "verified";
    else if (a.status === "verified" && allowed.includes("close_actions"))
        return "closed";
    else if (a.status === "closed" && allowed.includes("close_actions"))
        return "open";
}

export function scope(data: DemoData, actor: Account): WorkspaceData {
    const org = actor.organizationId;
    const allowed = grants[actor.role] ?? [];
    const members = data.memberships.filter((m) => m.organizationId === org);
    const all = data.projects.filter((p) => p.organizationId === org);
    const projects = all.filter(
        (p) =>
            allowed.includes("view_projects") &&
            (actor.role === "admin" || p.memberIds.includes(actor.id)),
    );
    const visible = new Set(projects.map((p) => p.id));
    const own = actor.role === "business_user";
    const orgIssues = data.issues.filter((i) =>
        all.some((p) => p.id === i.projectId),
    );
    const issues = orgIssues
        .filter((i) =>
            own ? i.assigneeId === actor.id : visible.has(i.projectId),
        )
        .map((i) => ({
            ...i,
            rating: ratingFor(
                typeFor(
                    data.projectTypes,
                    all.find((p) => p.id === i.projectId)!,
                ),
                i.severity,
            ),
        }));
    const actions = data.actions.filter((a) =>
        own
            ? a.ownerId === actor.id &&
              orgIssues.some((i) => i.id === a.issueId)
            : issues.some((i) => i.id === a.issueId),
    );
    const suggestions = data.suggestions.filter(
        (s) => visible.has(s.projectId) && allowed.includes("view_ai_run_log"),
    );
    const reviewable = suggestions
        .filter(
            (s) =>
                s.state === "proposed" &&
                ((s.feature === "issue_writer" &&
                    allowed.includes("write_issues")) ||
                    (s.feature === "risk_control_drafter" &&
                        allowed.includes("manage_risks_controls"))),
        )
        .map((s) => s.id);
    const transitions: WorkspaceData["transitions"] = {};
    for (const action of actions) {
        const next = nextStatus(action, actor, allowed);
        if (next) transitions[action.id] = next;
    }
    const teams: WorkspaceData["teams"] = {};
    if (allowed.includes("assign_project_team")) {
        for (const project of projects) {
            teams[project.id] = {
                add: members
                    .filter(
                        (m) => canJoin(m) && !project.memberIds.includes(m.id),
                    )
                    .map((m) => m.id),
                remove: project.memberIds.filter((id) =>
                    members.some((m) => m.id === id),
                ),
            };
        }
    }
    const activity = data.activity.filter(
        (event) =>
            event.organizationId === org &&
            allowed.includes("view_change_history") &&
            (event.projectId
                ? visible.has(event.projectId)
                : allowed.includes("manage_memberships")),
    );
    const people = new Set([
        actor.id,
        ...projects.map((p) => p.ownerId),
        ...issues.map((i) => i.assigneeId),
        ...actions.map((a) => a.ownerId),
        ...activity.map((a) => a.actorId),
    ]);
    return {
        allowed,
        teams,
        transitions,
        reviewable,
        activity,
        projects,
        issues,
        actions,
        suggestions,
        organizations: [actor.organization],
        previewAccounts: members.map((m) => ({ ...m, email: "" })),
        memberships: allowed.includes("manage_memberships")
            ? members
            : members
                  .filter(
                      (m) =>
                          people.has(m.id) ||
                          allowed.includes("assign_project_team"),
                  )
                  .map((m) => ({ ...m, email: "" })),
        projectTypes: own
            ? []
            : data.projectTypes.filter((t) => t.organizationId === org),
        tests: data.tests.filter((t) => visible.has(t.projectId)),
    };
}
