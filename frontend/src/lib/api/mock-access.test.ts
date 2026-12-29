import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { demoClient as client } from "./mock";
import type { Change } from "./client";

beforeEach(() => {
    // Enable browser persistence in the Node test environment.
    vi.stubGlobal("window", {});
    for (const key of ["localStorage", "sessionStorage"]) {
        const items = new Map<string, string>();
        vi.stubGlobal(key, {
            getItem: (key: string) => items.get(key) ?? null,
            setItem: (key: string, val: string) => items.set(key, val),
            removeItem: (key: string) => items.delete(key),
        });
    }
});
afterEach(() => {
    vi.unstubAllGlobals();
});
async function enter(id: string) {
    await client.demo!.preview(id);
    return client.workspace(id);
}
const create: Extract<Change, { kind: "create" }> = {
    kind: "create",
    project: {
        name: "New review",
        start: "",
        end: "",
        typeId: "proc",
        customFields: {},
    },
};
const assign: Extract<Change, { kind: "team" }> = {
    kind: "team",
    projectId: "p-proc",
    membershipId: "m-kai",
    operation: "assign",
};
it("scopes all project records by assignment and tenant", async () => {
    const pm = await enter("m-alex");
    expect(pm.projects.map((p) => p.id)).toEqual([
        "p-proc",
        "p-ap",
        "p-vendor",
    ]);
    expect(pm.activity.some((a) => a.projectId === "p-access")).toBe(false);
    await expect(
        client.change("m-alex", { ...assign, projectId: "p-access" }),
    ).rejects.toMatchObject({ status: 404 });
    await expect(
        client.change("m-alex", { ...assign, projectId: "p-north" }),
    ).rejects.toMatchObject({ status: 404 });
    await client.selectAccount("m-alex-n");
    await expect(client.workspace("m-alex")).rejects.toMatchObject({
        status: 403,
    });
    const viewer = await client.workspace("m-alex-n");
    for (const list of [
        viewer.projects,
        viewer.activity,
        viewer.issues,
        viewer.suggestions,
        viewer.actions,
        viewer.tests,
    ])
        expect(list).toEqual([]);
});
it("auto-assigns project managers, validates periods and rejects another tenant's type", async () => {
    await enter("m-alex");
    await client.change("m-alex", create);
    expect((await client.workspace("m-alex")).projects[0].memberIds).toEqual([
        "m-alex",
    ]);
    await expect(
        client.change("m-alex", {
            ...create,
            project: {
                ...create.project,
                start: "2026-11-01",
                end: "2026-01-01",
            },
        }),
    ).rejects.toMatchObject({ status: 400 });
    await expect(
        client.change("m-alex", {
            ...create,
            project: { ...create.project, typeId: "operations" },
        }),
    ).rejects.toMatchObject({ status: 404 });
});
it("only allows eligible assignments, rejects duplicates and revokes visibility on removal", async () => {
    await enter("m-alex");
    for (const membershipId of [
        "m-taylor",
        "m-casey",
        "m-sam",
        "m-riley",
        "m-owen",
    ]) {
        await expect(
            client.change("m-alex", { ...assign, membershipId }),
        ).rejects.toBeInstanceOf(Error);
    }
    await client.change("m-alex", assign);
    await expect(client.change("m-alex", assign)).rejects.toMatchObject({
        status: 400,
    });
    const viewer = await enter("m-kai");
    expect(viewer.projects).toHaveLength(2);
    expect(viewer.transitions).toEqual({});
    expect(viewer.teams).toEqual({});
    expect(viewer.suggestions).toHaveLength(0);
    await enter("m-sam");
    await client.change("m-sam", { ...assign, operation: "remove" });
    expect((await enter("m-kai")).projects.map((p) => p.id)).toEqual(["p-ap"]);
});
it.each(["m-jordan", "m-kai", "m-riley"])(
    "prevents %s from creating or assigning projects",
    async (id) => {
        const view = await enter(id);
        expect(view.allowed).not.toContain("create_projects");
        await expect(client.change(id, create)).rejects.toMatchObject({
            status: 403,
        });
        await expect(client.change(id, assign)).rejects.toBeInstanceOf(Error);
    },
);
it("restricts business users to their own issues and action submissions", async () => {
    const view = await enter("m-riley");
    expect(view.projects).toHaveLength(0);
    expect(view.issues.map((i) => i.id)).toEqual(["i-01", "i-02"]);
    expect(view.actions.map((a) => a.id)).toEqual(["a-01", "a-02"]);
    expect(view.transitions).toEqual({ "a-02": "submitted" });
    await expect(
        client.change("m-riley", {
            kind: "action",
            id: "a-01",
            status: "verified",
        }),
    ).rejects.toMatchObject({ status: 403 });
    await client.change("m-riley", {
        kind: "action",
        id: "a-02",
        status: "submitted",
    });
    expect((await client.workspace("m-riley")).transitions).toEqual({});
});
it("guards membership changes, preserves the last admin and records explicit rehires", async () => {
    const change: Extract<Change, { kind: "membership" }> = {
        kind: "membership",
        id: "m-sam",
        update: { kind: "status", status: "INACTIVE" },
        reason: "Role rotation",
    };
    await enter("m-alex");
    await expect(client.change("m-alex", change)).rejects.toMatchObject({
        status: 403,
    });
    await enter("m-sam");
    await expect(client.change("m-sam", change)).rejects.toThrow(
        /active admin/,
    );
    await expect(
        client.change("m-sam", { ...change, id: "m-kai", reason: " " }),
    ).rejects.toThrow(/reason/);
    await expect(
        client.change("m-sam", {
            ...change,
            id: "m-casey",
            update: { kind: "status", status: "ACTIVE" },
        }),
    ).rejects.toThrow(/rehire/);
    await client.change("m-sam", {
        ...change,
        id: "m-casey",
        update: { kind: "rehire" },
    });
    expect((await client.workspace("m-sam")).activity[0].description).toContain(
        "rehired Casey Rivera",
    );
    await client.change("m-sam", {
        ...change,
        id: "m-jordan",
        update: { kind: "role", role: "viewer" },
    });
    expect((await enter("m-jordan")).allowed).toEqual(["view_projects"]);
});
it("requires permission for the target of an AI decision", async () => {
    const pm = await enter("m-alex");
    expect(pm.reviewable).toEqual(["ai-01"]);
    await expect(
        client.change("m-alex", {
            kind: "suggestion",
            id: "ai-02",
            state: "accepted",
        }),
    ).rejects.toMatchObject({ status: 403 });
});
