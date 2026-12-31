import type { Id, Membership, Organization } from "@/lib/domain";
import { ApiError, createTransport, type Transport } from "./http";

// These are frontend operations and view models, independent of any wire format.
export type Account = Membership & { organization: Organization };
export interface Session {
    accounts: Account[];
    activeId: Id | null;
}
export interface Client {
    session(signal?: AbortSignal): Promise<Session | null>;
    login(credentials: { email: string; password: string }): Promise<Session>;
    selectAccount(membershipId: Id): Promise<Session>;
    logout(): Promise<void>;
}

// Supply a contract adapter once Backend confirms each operation and its decoder.
export function djangoClient(
    bind?: (transport: Transport) => Client,
    csrfBootstrap?: `/api/${string}`,
): Client {
    if (bind) return bind(createTransport(csrfBootstrap));
    const pending = async (): Promise<never> => {
        throw new ApiError(
            503,
            "Django API contracts are not configured for this deployment.",
        );
    };
    return {
        session: pending,
        login: pending,
        selectAccount: pending,
        logout: pending,
    };
}
