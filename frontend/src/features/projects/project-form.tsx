"use client";
import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { DynamicFields, readFields } from "@/components/ui/dynamic-fields";
import {
    validateConfiguration,
    type ProjectDraft,
    type ProjectType,
    ratingFor,
} from "@/lib/project-types";
import type { Project } from "@/lib/domain";
import { errorText } from "@/lib/api/http";

function TypeSummary({ type }: { type: ProjectType }) {
    return (
        <p className="type-summary">
            {type.labels.risk} / {type.labels.control} · {type.rounds.length}{" "}
            testing rounds
        </p>
    );
}
export function ProjectConfiguration({
    type,
    project,
}: {
    type?: ProjectType;
    project: Project;
}) {
    if (!type) return <>Configuration unavailable</>;
    return (
        <details className="type-details">
            <summary>{type.name}</summary>
            <TypeSummary type={type} />
            <dl>
                <dt>{type.labels.rating}</dt>
                <dd>{ratingFor(type, project.rating)?.label ?? "Unrated"}</dd>
                <dt>{type.labels.round}</dt>
                <dd>{project.round ?? "Not selected"}</dd>
                {type.fields.map((field) => (
                    <div key={field.key}>
                        <dt>{field.label}</dt>
                        <dd>{project.customFields[field.key] ?? "—"}</dd>
                    </div>
                ))}
            </dl>
        </details>
    );
}

export function ProjectForm({
    types,
    organization,
    create,
    close,
}: {
    types: ProjectType[];
    organization: string;
    create: (draft: ProjectDraft) => Promise<void>;
    close: () => void;
}) {
    const [typeId, setTypeId] = useState(types[0]?.id);
    const type = types.find((t) => t.id === typeId);
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    async function submit(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (busy || !type) return;
        const form = new FormData(event.currentTarget);
        const draft: ProjectDraft = {
            name: String(form.get("name")).trim(),
            typeId,
            start: String(form.get("start")),
            end: String(form.get("end")),
            rating: form.get("rating") ? Number(form.get("rating")) : undefined,
            round: String(form.get("round") ?? "") || undefined,
            customFields: readFields(type.fields, form),
        };
        const problem = !draft.name
            ? "Enter a project name."
            : draft.start && draft.end && draft.start > draft.end
              ? "End date must be on or after the start date."
              : validateConfiguration(type, draft);
        if (problem) {
            setError(problem);
            return;
        }
        setBusy(true);
        try {
            await create(draft);
        } catch (error) {
            setError(errorText(error));
        } finally {
            setBusy(false);
        }
    }
    return (
        <Modal
            title="Create audit project"
            close={() => {
                if (!busy) close();
            }}
        >
            <p>{organization}</p>
            {type ? (
                <form onSubmit={submit} className="project-form">
                    <label>
                        Project name
                        <Input
                            name="name"
                            required
                            maxLength={255}
                            data-initial-focus
                            placeholder="e.g. FY26 Vendor Review"
                        />
                    </label>
                    <label>
                        Project type
                        <select
                            value={typeId}
                            onChange={(e) => {
                                setTypeId(e.target.value);
                                setError("");
                            }}
                        >
                            {types.map((t) => (
                                <option key={t.id} value={t.id}>
                                    {t.name}
                                </option>
                            ))}
                        </select>
                    </label>
                    <div className="field-pair">
                        <label>
                            Start date
                            <Input type="date" name="start" />
                        </label>
                        <label>
                            End date
                            <Input type="date" name="end" />
                        </label>
                    </div>
                    <fieldset key={type.id}>
                        <legend>{type.name}</legend>
                        <TypeSummary type={type} />
                        <div className="field-pair">
                            <label>
                                {type.labels.rating}
                                <select name="rating">
                                    <option value="">Unrated</option>
                                    {type.ratings.map((r) => (
                                        <option key={r.rank} value={r.rank}>
                                            {r.label}
                                        </option>
                                    ))}
                                </select>
                            </label>
                            <label>
                                {type.labels.round}
                                <select name="round">
                                    <option value="">Not selected</option>
                                    {type.rounds.map((r) => (
                                        <option key={r}>{r}</option>
                                    ))}
                                </select>
                            </label>
                            <DynamicFields fields={type.fields} />
                        </div>
                    </fieldset>
                    {error && (
                        <p role="alert" className="form-error">
                            {error}
                        </p>
                    )}
                    <div className="modal-actions">
                        <Button
                            type="button"
                            variant="outline"
                            onClick={close}
                            disabled={busy}
                        >
                            Cancel
                        </Button>
                        <Button type="submit" disabled={busy}>
                            <Plus />
                            {busy ? "Creating…" : "Create project"}
                        </Button>
                    </div>
                </form>
            ) : (
                <p role="alert">
                    No project types are available for this organization.
                </p>
            )}
        </Modal>
    );
}
