import { DemoData, seed } from "./domain";
const KEY = "opengrc-demo-v1";
export function readDemo(): DemoData {
    if (typeof window === "undefined") return seed;
    try {
        const raw = localStorage.getItem(KEY);
        return raw ? (JSON.parse(raw) as DemoData) : seed;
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
