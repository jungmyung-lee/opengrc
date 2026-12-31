import { roleLabels, statusLabels } from "@/lib/domain";
import type { Account, Change, WorkspaceData } from "./client";
import { ApiError } from "./http";

export function changeMember(
    view: WorkspaceData,
    actor: Account,
    command: Extract<Change, { kind: "membership" }>,
) {
    if (!view.allowed.includes("manage_memberships")) throw new ApiError(403);
    const member = view.memberships.find((m) => m.id === command.id);
    if (!member) throw new ApiError(404);
    if (!command.reason.trim())
        throw new ApiError(400, "Give a reason for this change.");
    const { update } = command;
    if ((member.status === "LEAVER") !== (update.kind === "rehire"))
        throw new ApiError(400, "Use the explicit rehire action for leavers.");
    if (
        member.role === "admin" &&
        member.status === "ACTIVE" &&
        !view.memberships.some(
            (m) =>
                m.id !== member.id &&
                m.role === "admin" &&
                m.status === "ACTIVE",
        )
    ) {
        throw new ApiError(
            400,
            "Keep at least one active admin in the organization.",
        );
    }
    let description: string;
    if (update.kind === "role") {
        if (
            member.status !== "ACTIVE" ||
            member.role === update.role ||
            !Object.hasOwn(roleLabels, update.role)
        )
            throw new ApiError(
                400,
                "Choose a different role for an active membership.",
            );
        description = `changed ${member.name} from ${roleLabels[member.role]} to ${roleLabels[update.role]}`;
        member.role = update.role;
    } else {
        const next = update.kind === "rehire" ? "ACTIVE" : update.status;
        if (
            next === member.status ||
            !["ACTIVE", "INACTIVE", "LEAVER"].includes(next)
        )
            throw new ApiError(400, "Choose a different status.");
        description =
            update.kind === "rehire"
                ? `rehired ${member.name}`
                : `changed ${member.name} from ${statusLabels[member.status]} to ${statusLabels[next]}`;
        member.status = next;
    }
    return {
        organizationId: actor.organizationId,
        actorId: actor.id,
        when: new Date().toISOString(),
        description: description + " · " + command.reason.trim(),
    };
}
