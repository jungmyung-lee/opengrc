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
export type Permission =
    | "view_projects"
    | "create_projects"
    | "assign_project_team"
    | "manage_memberships"
    | "manage_organization_settings"
    | "view_ai_run_log"
    | "view_change_history"
    | "manage_risks_controls"
    | "write_issues"
    | "verify_actions"
    | "close_actions"
    | "update_assigned_actions";
export interface TeamOptions {
    add: Id[];
    remove: Id[];
}
export interface WorkspaceData extends DemoData {
    allowed: Permission[];
    teams: Record<Id, TeamOptions>;
    transitions: Record<Id, Action["status"]>;
    reviewable: Id[];
    previewAccounts?: Membership[];
}
export type MemberUpdate =
    | { kind: "status"; status: "ACTIVE" | "INACTIVE" | "LEAVER" }
    | { kind: "role"; role: Membership["role"] }
    | { kind: "rehire" };
export type Change =
    | {
          kind: "team";
          projectId: Id;
          membershipId: Id;
          operation: "assign" | "remove";
      }
    | { kind: "membership"; id: Id; update: MemberUpdate; reason: string }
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
    workspace(accountId: Id, signal?: AbortSignal): Promise<WorkspaceData>;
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
