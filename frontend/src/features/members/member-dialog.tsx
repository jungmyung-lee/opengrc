"use client";
import { useState } from "react";
import { toast } from "sonner";
import { Modal } from "@/components/ui/modal";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { roleLabels, type Membership, type Role } from "@/lib/domain";
import type { Change, MemberUpdate } from "@/lib/api/client";
import { errorText } from "@/lib/api/http";

export function MemberDialog({
    member,
    save,
    close,
}: {
    member: Membership;
    save: (command: Change) => Promise<void>;
    close: () => void;
}) {
    const [choice, setChoice] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    async function submit(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (!choice || busy) return;
        const reason = String(
            new FormData(event.currentTarget).get("reason"),
        ).trim();
        if (!reason) {
            setError("Enter a reason for this change.");
            return;
        }
        const update: MemberUpdate =
            choice === "rehire"
                ? { kind: "rehire" }
                : choice === "ACTIVE" ||
                    choice === "INACTIVE" ||
                    choice === "LEAVER"
                  ? { kind: "status", status: choice }
                  : { kind: "role", role: choice as Role };
        setBusy(true);
        try {
            await save({ kind: "membership", id: member.id, update, reason });
            toast.success("Membership updated");
            close();
        } catch (error) {
            setError(errorText(error));
        } finally {
            setBusy(false);
        }
    }
    return (
        <Modal
            title="Manage membership"
            close={() => {
                if (!busy) close();
            }}
        >
            <p>
                {member.name} · {roleLabels[member.role]} · {member.status}
            </p>
            <form className="project-form" onSubmit={submit}>
                <label>
                    Change
                    <select
                        required
                        data-initial-focus
                        value={choice}
                        onChange={(e) => {
                            setChoice(e.target.value);
                            setError("");
                        }}
                    >
                        <option value="">Select a change</option>
                        {member.status === "LEAVER" ? (
                            <option value="rehire">Rehire member</option>
                        ) : (
                            <>
                                {member.status === "ACTIVE" ? (
                                    <option value="INACTIVE">
                                        Deactivate membership
                                    </option>
                                ) : (
                                    <option value="ACTIVE">
                                        Reactivate membership
                                    </option>
                                )}
                                <option value="LEAVER">Mark as leaver</option>
                                {member.status === "ACTIVE" &&
                                    Object.entries(roleLabels)
                                        .filter(([key]) => key !== member.role)
                                        .map(([key, label]) => (
                                            <option key={key} value={key}>
                                                Change role to {label}
                                            </option>
                                        ))}
                            </>
                        )}
                    </select>
                </label>
                <label>
                    Reason
                    <Input name="reason" required maxLength={500} />
                </label>
                {error && (
                    <p role="alert" className="form-error">
                        {error}
                    </p>
                )}
                <div className="modal-actions">
                    <Button
                        type="button"
                        variant="outline"
                        disabled={busy}
                        onClick={close}
                    >
                        Cancel
                    </Button>
                    <Button type="submit" disabled={busy || !choice}>
                        {busy
                            ? "Saving…"
                            : choice === "rehire"
                              ? "Confirm rehire"
                              : "Save change"}
                    </Button>
                </div>
            </form>
        </Modal>
    );
}
