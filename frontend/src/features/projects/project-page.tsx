"use client";

import { Filter, MoreHorizontal, Search } from "lucide-react";
import { typeFor, type ProjectType } from "@/lib/project-types";
import { ProjectConfiguration } from "./project-form";
import { toast } from "sonner";
import type { Membership, Project } from "@/lib/domain";
import { format, shortDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Status, Empty } from "@/components/ui/display";

export function ProjectPage({
    projects,
    types,
    members,
    query,
    setQuery,
    onNew,
}: {
    projects: Project[];
    types: ProjectType[];
    members: Membership[];
    query: string;
    setQuery: (q: string) => void;
    onNew?: () => void;
}) {
    return (
        <section className="panel register-panel">
            <div className="panel-heading">
                <div>
                    <h2>Project register</h2>
                    <p>Projects visible to the selected demo membership</p>
                </div>
                <Button variant="outline" onClick={() => setQuery("")}>
                    <Filter size={14} /> Clear filters
                </Button>
            </div>
            <div className="table-tools">
                <label className="table-search">
                    <Search size={14} />
                    <input
                        aria-label="Filter projects"
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        placeholder="Search project or type"
                    />
                </label>
                <span className="result-count">{projects.length} projects</span>
            </div>
            <div className="table-scroll">
                <table>
                    <thead>
                        <tr>
                            <th>PROJECT</th>
                            <th>TYPE</th>
                            <th>OWNER</th>
                            <th>STATUS</th>
                            <th>PERIOD</th>
                            <th>PROGRESS</th>
                            <th />
                        </tr>
                    </thead>
                    <tbody>
                        {projects.map((p) => (
                            <tr key={p.id}>
                                <td>
                                    <b className="project-name">{p.name}</b>
                                    <small className="cell-sub">{p.id}</small>
                                </td>
                                <td data-label="Type">
                                    <ProjectConfiguration
                                        type={typeFor(types, p)}
                                        project={p}
                                    />
                                </td>
                                <td data-label="Owner">
                                    {members.find((m) => m.id === p.ownerId)
                                        ?.name ?? "Unassigned"}
                                </td>
                                <td data-label="Status">
                                    <Status value={p.status} />
                                </td>
                                <td data-label="Period">
                                    {shortDate(p.start)} – {shortDate(p.end)}
                                </td>
                                <td data-label="Progress">
                                    <div className="progress-cell">
                                        <div className="progress-track">
                                            <i
                                                style={{
                                                    width: `${p.progress}%`,
                                                }}
                                            />
                                        </div>
                                        <small>{p.progress}%</small>
                                    </div>
                                </td>
                                <td data-label="Options">
                                    <button
                                        className="row-action"
                                        aria-label={`More options for ${p.name}`}
                                        onClick={() =>
                                            toast(
                                                `${p.name} · ${format(p.status)}`,
                                            )
                                        }
                                    >
                                        <MoreHorizontal size={16} />
                                    </button>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
                {!projects.length && (
                    <Empty
                        title="No matching projects"
                        body={
                            onNew
                                ? "Try another search or create a project."
                                : "There are no visible projects matching this view."
                        }
                        action={onNew}
                    />
                )}
            </div>
            <div className="table-footer">
                Showing {projects.length} projects
                <span>Portfolio state is saved in this browser</span>
            </div>
        </section>
    );
}
