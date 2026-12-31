"use client";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { roleLabels, type Membership, type Project } from "@/lib/domain";
import { errorText } from "@/lib/api/http";
import type { Change, TeamOptions } from "@/lib/api/client";

export function TeamDialog({
    project,
    members,
    team,
    save,
    close,
}: {
    project: Project;
    members: Membership[];
    team: TeamOptions;
    save: (change: Change) => Promise<void>;
    close: () => void;
}) {
    const [error, setError] = useState("");
    const [pending, setPending] = useState(false);
    const [removing, setRemoving] = useState("");
    const [assignment, setAssignment] = useState("");
    const assigned = members.filter((m) => project.memberIds.includes(m.id));
    const candidates = members.filter((m) => team.add.includes(m.id));
    async function change(
        membershipId: string,
        operation: "assign" | "remove",
    ) {
        if (!membershipId || pending) return;
        setPending(true);
        setError("");
        try {
            await save({
                kind: "team",
                projectId: project.id,
                membershipId,
                operation,
            });
            setAssignment("");
            setRemoving("");
            toast.success(
                operation === "assign"
                    ? "Team member assigned"
                    : "Assignment removed",
            );
        } catch (error) {
            setError(errorText(error));
        } finally {
            setPending(false);
        }
    }
    return (
        <Modal
            title="Manage project team"
            close={() => {
                if (!pending) close();
            }}
        >
            <p>{project.name}</p>
            <form
                className="project-form"
                onSubmit={(e) => {
                    e.preventDefault();
                    void change(assignment, "assign");
                }}
            >
                <label>
                    Assign a member
                    <select
                        required
                        data-initial-focus
                        value={assignment}
                        onChange={(e) => setAssignment(e.target.value)}
                        disabled={pending || !candidates.length}
                    >
                        <option value="">
                            {candidates.length
                                ? "Choose a member"
                                : "No eligible members left"}
                        </option>
                        {candidates.map((m) => (
                            <option value={m.id} key={m.id}>
                                {m.name} · {roleLabels[m.role]}
                            </option>
                        ))}
                    </select>
                </label>
                <Button disabled={pending || !assignment} type="submit">
                    Assign to project
                </Button>
            </form>
            {error && (
                <p className="form-error" role="alert">
                    {error}
                </p>
            )}
            <h3 className="team-heading">
                Assigned members ({assigned.length})
            </h3>
            {!assigned.length && (
                <p>No assignments yet. Admins have organization-wide access.</p>
            )}
            {assigned.map((m) => (
                <div className="team-line" key={m.id}>
                    <span>
                        <b>{m.name}</b>
                        <small>
                            {roleLabels[m.role]} · {m.status}
                        </small>
                    </span>
                    {team.remove.includes(m.id) &&
                        (removing === m.id ? (
                            <div className="team-options">
                                <Button
                                    disabled={pending}
                                    size="sm"
                                    variant="outline"
                                    onClick={() => setRemoving("")}
                                >
                                    Cancel
                                </Button>
                                <Button
                                    disabled={pending}
                                    variant="destructive"
                                    size="sm"
                                    onClick={() => change(m.id, "remove")}
                                >
                                    Confirm removal
                                </Button>
                            </div>
                        ) : (
                            <Button
                                size="sm"
                                disabled={pending}
                                variant="outline"
                                aria-label={`Remove ${m.name}`}
                                onClick={() => setRemoving(m.id)}
                            >
                                Remove
                            </Button>
                        ))}
                </div>
            ))}
            <div className="modal-actions">
                <Button variant="outline" disabled={pending} onClick={close}>
                    Done
                </Button>
            </div>
        </Modal>
    );
}
