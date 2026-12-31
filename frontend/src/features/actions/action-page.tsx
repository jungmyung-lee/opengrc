"use client";

import { ArrowRight } from "lucide-react";
import type { Action, DemoData } from "@/lib/domain";
import { shortDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Status, Empty } from "@/components/ui/display";

export function ActionPage({
    actions,
    issues,
    members,
    onUpdate,
    transitions,
}: {
    actions: Action[];
    issues: DemoData["issues"];
    members: DemoData["memberships"];
    transitions: Record<string, Action["status"]>;
    onUpdate: (a: Action) => void;
}) {
    return (
        <section className="panel register-panel">
            <div className="panel-heading">
                <div>
                    <h2>Remediation action register</h2>
                    <p>Track owner commitments and completion status</p>
                </div>
                <span className="count-chip">{actions.length} actions</span>
            </div>
            <div className="table-scroll">
                <table>
                    <thead>
                        <tr>
                            <th>ACTION</th>
                            <th>RELATED ISSUE</th>
                            <th>OWNER</th>
                            <th>DUE DATE</th>
                            <th>STATUS</th>
                            <th>WORKFLOW</th>
                        </tr>
                    </thead>
                    <tbody>
                        {actions.map((a) => (
                            <tr key={a.id}>
                                <td>
                                    <b className="project-name">{a.title}</b>
                                    <small className="cell-sub">{a.id}</small>
                                </td>
                                <td data-label="Related issue">
                                    {issues.find((i) => i.id === a.issueId)
                                        ?.title ?? "Related issue"}
                                </td>
                                <td data-label="Owner">
                                    {members.find((m) => m.id === a.ownerId)
                                        ?.name ?? "You"}
                                </td>
                                <td data-label="Due date">
                                    {shortDate(a.dueDate)}
                                </td>
                                <td data-label="Status">
                                    <Status value={a.status} />
                                </td>
                                <td data-label="Workflow">
                                    {transitions[a.id] ? (
                                        <Button
                                            variant="outline"
                                            size="sm"
                                            className="text-primary"
                                            onClick={() => onUpdate(a)}
                                        >
                                            {
                                                {
                                                    submitted: "Submit",
                                                    verified: "Verify",
                                                    closed: "Close",
                                                    open: "Reopen",
                                                    rejected: "Reject",
                                                }[transitions[a.id]]
                                            }
                                            <ArrowRight className="size-3" />
                                        </Button>
                                    ) : (
                                        <span>Read only</span>
                                    )}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
                {!actions.length && (
                    <Empty
                        title="No actions assigned"
                        body="Assigned remediation work will appear here."
                    />
                )}
            </div>
        </section>
    );
}
