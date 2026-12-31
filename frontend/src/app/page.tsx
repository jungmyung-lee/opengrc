import { SessionGate } from "@/features/auth/session-gate";

export default function Home() {
    return <SessionGate />;
}
