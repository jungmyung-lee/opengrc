"use client";

import type { DemoData, Project } from "@/lib/domain";
import { Status, Empty } from "@/components/ui/display";

export function IssuePage({
    issues,
    projects,
    members,
}: {
    issues: DemoData["issues"];
    projects: Project[];
    members: DemoData["memberships"];
}) {
    return (
        <section className="panel register-panel">
            <div className="panel-heading">
                <div>
                    <h2>Issue register</h2>
                    <p>Findings connected to the visible project portfolio</p>
                </div>
                <span className="count-chip">{issues.length} records</span>
            </div>
            <div className="table-scroll">
                <table>
                    <thead>
                        <tr>
                            <th>ISSUE</th>
                            <th>PROJECT</th>
                            <th>SEVERITY</th>
                            <th>STATUS</th>
                            <th>ASSIGNEE</th>
                            <th>RECOMMENDATION</th>
                        </tr>
                    </thead>
                    <tbody>
                        {issues.map((i) => (
                            <tr key={i.id}>
                                <td>
                                    <b className="project-name">{i.title}</b>
                                    <small className="cell-sub">{i.id}</small>
                                </td>
                                <td data-label="Project">
                                    {
                                        projects.find(
                                            (p) => p.id === i.projectId,
                                        )?.name
                                    }
                                </td>
                                <td data-label="Severity">
                                    <span
                                        className={`severity severity-${i.severity}`}
                                    >
                                        {
                                            [
                                                "",
                                                "Low",
                                                "Moderate",
                                                "High",
                                                "Critical",
                                            ][i.severity]
                                        }
                                    </span>
                                </td>
                                <td data-label="Status">
                                    <Status value={i.status} />
                                </td>
                                <td data-label="Assignee">
                                    {members.find((m) => m.id === i.assigneeId)
                                        ?.name ?? "Unassigned"}
                                </td>
                                <td
                                    data-label="Recommendation"
                                    className="recommendation"
                                >
                                    {i.recommendation}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
                {issues.length === 0 && (
                    <Empty
                        title="No issues in this view"
                        body="Issues appear here when they are connected to visible projects."
                    />
                )}
            </div>
        </section>
    );
}
