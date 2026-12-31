"use client";
import { ActivityRow } from "@/components/ui/display";
import type { WorkspaceData } from "@/lib/api/client";

export function ActivityFeed({
    data,
    limit,
}: {
    data: WorkspaceData;
    limit?: number;
}) {
    if (!data.activity.length)
        return <p className="empty-inline">No recent activity.</p>;
    return data.activity.slice(0, limit).map((event, index) => {
        const actor = data.memberships.find((m) => m.id === event.actorId);
        const name = actor?.name ?? "Member";
        const project = data.projects.find((p) => p.id === event.projectId);
        return (
            <ActivityRow
                key={event.when + "-" + index}
                name={name}
                initials={name
                    .split(" ")
                    .map((n) => n[0])
                    .join("")}
                text={event.description}
                meta={`${project?.name ?? "Organization"} · ${new Date(event.when).toLocaleString("en-US")}`}
                tone={["blue", "green", "amber"][index % 3]}
            />
        );
    });
}
export function HistoryPage({ data }: { data: WorkspaceData }) {
    return (
        <section className="panel history-panel">
            <div className="panel-heading">
                <h2>Recent activity</h2>
            </div>
            <ActivityFeed data={data} />
        </section>
    );
}
