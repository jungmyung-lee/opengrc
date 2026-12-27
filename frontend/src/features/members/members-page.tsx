"use client";

import { LockKeyhole } from "lucide-react";
import { roleLabels, type DemoData, type Role } from "@/lib/domain";
import { Status } from "@/components/ui/display";

export function MembersPage({
    members,
    role,
}: {
    members: DemoData["memberships"];
    role: Role;
}) {
    return (
        <>
            <section className="panel register-panel">
                <div className="panel-heading">
                    <div>
                        <h2>Organization members</h2>
                        <p>Membership roles and access status · demo view</p>
                    </div>
                    <span className="count-chip">{members.length} members</span>
                </div>
                <div className="table-scroll">
                    <table>
                        <thead>
                            <tr>
                                <th>MEMBER</th>
                                <th>EMAIL</th>
                                <th>ROLE</th>
                                <th>STATUS</th>
                                <th>ACCESS</th>
                            </tr>
                        </thead>
                        <tbody>
                            {members.map((m) => (
                                <tr key={m.id}>
                                    <td>
                                        <div className="member-cell">
                                            <span className="avatar light">
                                                {m.name
                                                    .split(" ")
                                                    .map((x) => x[0])
                                                    .join("")}
                                            </span>
                                            <b>{m.name}</b>
                                        </div>
                                    </td>
                                    <td>{m.email}</td>
                                    <td>{roleLabels[m.role]}</td>
                                    <td>
                                        <Status value={m.status} />
                                    </td>
                                    <td>
                                        {m.status === "ACTIVE"
                                            ? "Workspace enabled"
                                            : "Access unavailable"}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </section>
            <div className="info-banner">
                <LockKeyhole size={17} />
                <span>
                    <b>Frontend role preview</b> The selected {roleLabels[role]}{" "}
                    experience demonstrates role-aware screens. Client-side
                    controls do not enforce access security.
                </span>
            </div>
        </>
    );
}
