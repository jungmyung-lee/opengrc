import { readDemo } from "@/lib/mock-store";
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
export const demoClient: Client = {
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
