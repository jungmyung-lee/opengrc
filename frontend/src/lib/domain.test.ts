import { describe, expect, it } from "vitest";
import { roleLabels, seed } from "./domain";

describe("synthetic domain seed", () => {
    it("keeps each project, issue, and action connected within its organization", () => {
        const memberships = new Map(seed.memberships.map((m) => [m.id, m]));
        const projects = new Map(seed.projects.map((p) => [p.id, p]));
        const issues = new Map(seed.issues.map((i) => [i.id, i]));
        for (const project of seed.projects)
            expect(memberships.get(project.ownerId)?.organizationId).toBe(
                project.organizationId,
            );
        for (const issue of seed.issues)
            expect(projects.get(issue.projectId)?.organizationId).toBeTruthy();
        for (const action of seed.actions)
            expect(issues.has(action.issueId)).toBe(true);
    });

    it("includes all five membership role labels and a second tenant", () => {
        expect(Object.keys(roleLabels)).toEqual([
            "admin",
            "project_manager",
            "auditor",
            "viewer",
            "business_user",
        ]);
        expect(new Set(seed.organizations.map((o) => o.id)).size).toBe(2);
        expect(seed.memberships.some((m) => m.status === "INACTIVE")).toBe(
            true,
        );
        expect(seed.memberships.some((m) => m.status === "LEAVER")).toBe(true);
    });
});
