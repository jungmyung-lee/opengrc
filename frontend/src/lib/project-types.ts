import type { Id, Project } from "./domain";

export type Field = { key: string; label: string; required?: boolean } & (
    | { kind: "text" | "date" }
    | { kind: "number"; min?: number }
    | { kind: "choice"; options: string[] }
);
export type Values = Record<string, string | number>;
export type Rating = {
    rank: number;
    label: string;
    tone: "low" | "medium" | "high" | "critical";
};
export interface ProjectType {
    id: Id;
    name: string;
    organizationId: Id;
    labels: { risk: string; control: string; rating: string; round: string };
    ratings: Rating[];
    rounds: string[];
    fields: Field[];
}
export type ProjectDraft = Pick<
    Project,
    "name" | "typeId" | "start" | "end" | "customFields" | "rating" | "round"
>;

export function typeFor(types: ProjectType[], project: Project) {
    return types.find(
        (t) =>
            t.id === project.typeId &&
            t.organizationId === project.organizationId,
    );
}
export function ratingFor(type: ProjectType | undefined, rank?: number) {
    return type?.ratings.find((r) => r.rank === rank);
}
export function validateConfiguration(
    type: ProjectType,
    project: ProjectDraft,
) {
    if (!project.name.trim() || project.name.trim().length > 255)
        return "Enter a project name of up to 255 characters.";
    if (
        (project.start && !validDate(project.start)) ||
        (project.end && !validDate(project.end))
    )
        return "Enter a valid project period.";
    if (project.start && project.end && project.start > project.end)
        return "End date must be on or after the start date.";
    if (project.rating !== undefined && !ratingFor(type, project.rating))
        return "Choose a rating from the selected scale.";
    if (project.round && !type.rounds.includes(project.round))
        return "Choose a valid testing round.";
    const values = project.customFields;
    if (
        Object.keys(values).some(
            (key) => !type.fields.some((field) => field.key === key),
        )
    )
        return "A field does not belong to this project type.";
    for (const field of type.fields) {
        const value = values[field.key];
        if (value === undefined || String(value).trim() === "") {
            if (field.required) return `${field.label} is required.`;
            continue;
        }
        if (
            field.kind === "number" &&
            (typeof value !== "number" ||
                !Number.isFinite(value) ||
                (field.min !== undefined && value < field.min))
        )
            return `Check ${field.label}.`;
        if (field.kind === "choice" && !field.options.includes(String(value)))
            return `Choose a valid ${field.label}.`;
        if (field.kind === "date" && !validDate(String(value)))
            return `Check ${field.label}.`;
    }
}
export function validDate(value: string) {
    return (
        /^\d{4}-\d{2}-\d{2}$/.test(value) &&
        !Number.isNaN(Date.parse(value)) &&
        new Date(value).toISOString().slice(0, 10) === value
    );
}
