import { scope } from "./mock-access";
import { changeMember } from "./mock-members";
import { validateConfiguration } from "@/lib/project-types";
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
    return { data, view: scope(data, actor), actor };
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
                if (!view.allowed.includes("create_projects"))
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
                        name: command.project.name.trim(),
                        memberIds:
                            actor.role === "project_manager" ? [actor.id] : [],
                        id: "p-" + crypto.randomUUID(),
                        organizationId: actor.organizationId,
                        ownerId: actor.id,
                        status: "planning",
                        progress: 0,
                    },
                    ...data.projects,
                ];
                data.activity.unshift({
                    organizationId: actor.organizationId,
                    actorId: actor.id,
                    projectId: data.projects[0].id,
                    description: "created the project",
                    when: new Date().toISOString(),
                });
                break;
            }
            case "membership": {
                data.activity.unshift(changeMember(view, actor, command));
                break;
            }
            case "team": {
                const project = view.projects.find(
                    (p) => p.id === command.projectId,
                );
                if (!project) throw new ApiError(404);
                const team = view.teams[project.id];
                if (!team) throw new ApiError(403);
                const member = view.memberships.find(
                    (m) => m.id === command.membershipId,
                );
                if (!member) throw new ApiError(404);
                if (command.operation === "assign") {
                    if (!team.add.includes(member.id))
                        throw new ApiError(
                            400,
                            "Choose an eligible member who is not already assigned.",
                        );
                    project.memberIds.push(member.id);
                } else {
                    if (!team.remove.includes(member.id))
                        throw new ApiError(404);
                    project.memberIds = project.memberIds.filter(
                        (id) => id !== member.id,
                    );
                }
                data.activity.unshift({
                    organizationId: actor.organizationId,
                    actorId: actor.id,
                    projectId: project.id,
                    description:
                        (command.operation === "assign"
                            ? "assigned "
                            : "removed ") + member.name,
                    when: new Date().toISOString(),
                });
                break;
            }
            case "action":
                if (!view.actions.some((a) => a.id === command.id))
                    throw new ApiError(404);
                if (
                    !view.transitions[command.id] ||
                    view.transitions[command.id] !== command.status
                )
                    throw new ApiError(403);
                data.actions = data.actions.map((a) =>
                    a.id === command.id ? { ...a, status: command.status } : a,
                );
                break;
            case "suggestion":
                if (!view.suggestions.some((s) => s.id === command.id))
                    throw new ApiError(404);
                if (!view.reviewable.includes(command.id))
                    throw new ApiError(403);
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
