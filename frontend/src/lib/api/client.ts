import type { ProjectDraft } from "@/lib/project-types";
import type {
    DemoData,
    Id,
    Membership,
    Organization,
    Action,
    Suggestion,
} from "@/lib/domain";
import { ApiError, createTransport, type Transport } from "./http";

// These are frontend operations and view models, independent of any wire format.
export type Account = Membership & { organization: Organization };
export interface Session {
    accounts: Account[];
    activeId: Id | null;
}
export type Change =
    | {
          kind: "create";
          project: ProjectDraft;
      }
    | { kind: "action"; id: Id; status: Action["status"] }
    | {
          kind: "suggestion";
          id: Id;
          edited?: string;
          state: Suggestion["state"];
      };
export interface Client {
    workspace(accountId: Id, signal?: AbortSignal): Promise<DemoData>;
    change(accountId: Id, command: Change): Promise<void>;
    demo?: {
        preview(membershipId: Id): Promise<Session>;
        reset(): Promise<Session | null>;
    };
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
        workspace: pending,
        change: pending,
        session: pending,
        login: pending,
        selectAccount: pending,
        logout: pending,
    };
}
