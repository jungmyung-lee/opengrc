import { DemoData, seed } from "./domain";
const KEY = "opengrc-demo-v1";
export function readDemo(): DemoData {
    if (typeof window === "undefined") return structuredClone(seed);
    try {
        const raw = localStorage.getItem(KEY);
        if (!raw) return structuredClone(seed);
        const data = JSON.parse(raw) as DemoData;
        // Earlier demo snapshots only recorded membership IDs.
        data.memberships = data.memberships.map((m) => ({
            ...m,
            userId:
                m.userId ??
                seed.memberships.find((item) => item.id === m.id)?.userId ??
                m.id,
        }));
        data.suggestions = data.suggestions.map((s) => ({
            ...s,
            projectId:
                s.projectId ??
                seed.suggestions.find((item) => item.id === s.id)?.projectId ??
                "",
        }));
        data.activity ??= structuredClone(seed.activity);
        for (const member of seed.memberships) {
            if (!data.memberships.some((m) => m.id === member.id))
                data.memberships.push({ ...member });
        }
        data.projectTypes ??= seed.projectTypes;
        data.projects = data.projects.map((p) => {
            const legacy = p as typeof p & { type?: string };
            const typeId =
                p.typeId ??
                data.projectTypes.find(
                    (t) =>
                        t.organizationId === p.organizationId &&
                        t.name === legacy.type,
                )?.id ??
                "";
            return {
                ...p,
                typeId,
                customFields: p.customFields ?? {},
                memberIds: p.memberIds ??
                    seed.projects.find((item) => item.id === p.id)
                        ?.memberIds ?? [p.ownerId],
            };
        });
        return data;
    } catch {
        return structuredClone(seed);
    }
}
export function writeDemo(data: DemoData) {
    if (typeof window !== "undefined")
        localStorage.setItem(KEY, JSON.stringify(data));
}
export function resetDemo() {
    if (typeof window !== "undefined") localStorage.removeItem(KEY);
}
