import { ratingFor, typeFor, validateConfiguration } from "@/lib/project-types";
import { readDemo, writeDemo, resetDemo } from "@/lib/mock-store";
import type { DemoData, Id } from "@/lib/domain";
import type { Client, Session } from "./client";
import { ApiError } from "./http";

const KEY = "opengrc-demo-session";
type Identity = { userId: Id; activeId: Id | null; expires: number };

function resolveSession(identity: Identity, data: DemoData): Session {
    const accounts = data.memberships
        .filter((m) => m.userId === identity.userId && m.status === "ACTIVE")
        .flatMap((m) => {
            const organization = data.organizations.find(
                (o) => o.id === m.organizationId,
            );
            return organization ? [{ ...m, organization }] : [];
        });
    if (!accounts.length)
        throw new ApiError(403, "This account has no active memberships.");
    const activeId =
        accounts.length === 1
            ? accounts[0].id
            : (accounts.find((m) => m.id === identity.activeId)?.id ?? null);
    return { accounts, activeId };
}
function identity(): Identity | null {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    let value: Identity | undefined;
    try {
        value = JSON.parse(raw);
    } catch {
        /* Invalid sessions are discarded below. */
    }
    if (
        !value ||
        !Number.isFinite(value.expires) ||
        value.expires <= Date.now()
    ) {
        sessionStorage.removeItem(KEY);
        throw new ApiError(401);
    }
    return value;
}
function start(value: Identity) {
    const session = resolveSession(value, readDemo());
    sessionStorage.setItem(
        KEY,
        JSON.stringify({ ...value, activeId: session.activeId }),
    );
    return session;
}
function currentScope(activeId: Id) {
    const current = identity();
    if (!current) throw new ApiError(401);
    const data = readDemo();
    const session = resolveSession(current, data);
    const actor = session.accounts.find(
        (a) => a.id === activeId && a.id === session.activeId,
    );
    if (!actor) throw new ApiError(403);
    const org = actor.organizationId;
    const projects = data.projects.filter(
        (p) =>
            p.organizationId === org &&
            (actor.role === "admin" ||
                (actor.role !== "business_user" && p.ownerId === actor.id)),
    );
    const ids = new Set(projects.map((p) => p.id));
    const orgIds = new Set(
        data.projects.filter((p) => p.organizationId === org).map((p) => p.id),
    );
    const issues = data.issues.filter((i) =>
        actor.role === "business_user"
            ? orgIds.has(i.projectId) && i.assigneeId === actor.id
            : ids.has(i.projectId),
    );
    const view: DemoData = {
        organizations: [actor.organization],
        memberships: data.memberships.filter((m) => m.organizationId === org),
        projects,
        projectTypes:
            actor.role === "business_user"
                ? []
                : data.projectTypes.filter((t) => t.organizationId === org),
        issues: issues.map((i) => {
            const project = data.projects.find((p) => p.id === i.projectId);
            return {
                ...i,
                rating: ratingFor(
                    project && typeFor(data.projectTypes, project),
                    i.severity,
                ),
            };
        }),
        tests: data.tests.filter((t) => ids.has(t.projectId)),
        actions: data.actions.filter(
            (a) =>
                issues.some((i) => i.id === a.issueId) &&
                (actor.role !== "business_user" || a.ownerId === actor.id),
        ),
        suggestions: data.suggestions.filter((s) => ids.has(s.projectId)),
    };
    return { data, view, actor };
}

export const demoClient: Client = {
    demo: {
        async preview(activeId) {
            const member = readDemo().memberships.find(
                (m) => m.id === activeId,
            );
            if (!member || member.status !== "ACTIVE") throw new ApiError(403);
            return start({
                userId: member.userId,
                activeId,
                expires: Date.now() + 8 * 60 * 60 * 1000,
            });
        },
        async reset() {
            resetDemo();
            return demoClient.session();
        },
    },
    async workspace(activeId) {
        return currentScope(activeId).view;
    },
    async change(activeId, command) {
        const { data, view, actor } = currentScope(activeId);
        switch (command.kind) {
            case "create": {
                if (!["admin", "project_manager"].includes(actor.role))
                    throw new ApiError(403);
                const type = view.projectTypes.find(
                    (t) => t.id === command.project.typeId,
                );
                if (!type) throw new ApiError(404);
                const error = validateConfiguration(type, command.project);
                if (error) throw new ApiError(400, error);
                data.projects = [
                    {
                        ...command.project,
                        id: "p-" + crypto.randomUUID(),
                        organizationId: actor.organizationId,
                        ownerId: actor.id,
                        status: "planning",
                        progress: 0,
                    },
                    ...data.projects,
                ];
                break;
            }
            case "action":
                if (!view.actions.some((a) => a.id === command.id))
                    throw new ApiError(404);
                data.actions = data.actions.map((a) =>
                    a.id === command.id ? { ...a, status: command.status } : a,
                );
                break;
            case "suggestion":
                if (!view.suggestions.some((s) => s.id === command.id))
                    throw new ApiError(404);
                data.suggestions = data.suggestions.map((s) =>
                    s.id === command.id
                        ? { ...s, state: command.state, edited: command.edited }
                        : s,
                );
                break;
        }
        writeDemo(data);
    },
    async session() {
        const current = identity();
        return current && resolveSession(current, readDemo());
    },
    async login({ email, password }) {
        const member = readDemo().memberships.find(
            (m) => m.email === email.toLowerCase().trim(),
        );
        if (!member || password !== "demo")
            throw new ApiError(400, "Check the demo email and password.");
        return start({
            userId: member.userId,
            activeId: null,
            expires: Date.now() + 8 * 60 * 60 * 1000,
        });
    },
    async selectAccount(activeId) {
        const current = identity();
        if (!current) throw new ApiError(401);
        if (
            !resolveSession(current, readDemo()).accounts.some(
                (a) => a.id === activeId,
            )
        )
            throw new ApiError(403);
        return start({ ...current, activeId });
    },
    async logout() {
        sessionStorage.removeItem(KEY);
    },
};
