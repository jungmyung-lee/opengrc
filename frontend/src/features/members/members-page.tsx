"use client";

import { useState } from "react";
import { MemberDialog } from "./member-dialog";
import { Button } from "@/components/ui/button";
import type { Change } from "@/lib/api/client";
import { roleLabels, type DemoData } from "@/lib/domain";
import { Status } from "@/components/ui/display";

export function MembersPage({
    members,
    save,
}: {
    members: DemoData["memberships"];
    save: (command: Change) => Promise<void>;
}) {
    const [selected, setSelected] = useState("");
    const current = members.find((m) => m.id === selected);
    return (
        <>
            <section className="panel register-panel">
                <div className="panel-heading">
                    <div>
                        <h2>Organization members</h2>
                        <p>Manage roles, access and rehires</p>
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
                                    <td data-label="Email">{m.email}</td>
                                    <td data-label="Role">
                                        {roleLabels[m.role]}
                                    </td>
                                    <td data-label="Status">
                                        <Status value={m.status} />
                                    </td>
                                    <td data-label="Access">
                                        <Button
                                            size="sm"
                                            variant="outline"
                                            aria-label={`Manage ${m.name}`}
                                            onClick={() => setSelected(m.id)}
                                        >
                                            Manage
                                        </Button>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </section>
            {current && (
                <MemberDialog
                    member={current}
                    save={save}
                    close={() => setSelected("")}
                />
            )}
            <p className="info-banner">
                Changes require a reason and appear in audit history. Keep at
                least one active Admin.
            </p>
        </>
    );
}
