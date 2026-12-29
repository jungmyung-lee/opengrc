import { DemoData, seed } from "./domain";
const KEY = "opengrc-demo-v1";
export function readDemo(): DemoData {
    if (typeof window === "undefined") return seed;
    try {
        const raw = localStorage.getItem(KEY);
        if (!raw) return seed;
        const data = JSON.parse(raw) as DemoData;
        // Earlier demo snapshots only recorded membership IDs.
        data.memberships = data.memberships.map((m) => ({
            ...m,
            userId:
                m.userId ??
                seed.memberships.find((item) => item.id === m.id)?.userId ??
                m.id,
        }));
        return data;
    } catch {
        return seed;
    }
}
export function writeDemo(data: DemoData) {
    if (typeof window !== "undefined")
        localStorage.setItem(KEY, JSON.stringify(data));
}
export function resetDemo() {
    if (typeof window !== "undefined") localStorage.removeItem(KEY);
}
