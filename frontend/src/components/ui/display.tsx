"use client";

import { FolderKanban, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { format } from "@/lib/format";

export function Status({ value }: { value: string }) {
    const tone =
        value === "closed" ||
        value === "verified" ||
        value === "signed_off" ||
        value === "accepted"
            ? "green"
            : value === "fieldwork" ||
                value === "in_progress" ||
                value === "submitted" ||
                value === "in_remediation"
              ? "blue"
              : value === "planning" || value === "proposed" || value === "open"
                ? "amber"
                : "slate";
    return <span className={`status status-${tone}`}>{format(value)}</span>;
}
export function ActivityRow({
    initials,
    name,
    text,
    meta,
    tone,
}: {
    initials: string;
    name: string;
    text: string;
    meta: string;
    tone: string;
}) {
    return (
        <div className="activity-row">
            <span className={`activity-avatar ${tone}`}>{initials}</span>
            <span>
                <b>{name}</b> {text}
                <small>{meta}</small>
            </span>
        </div>
    );
}
export function Empty({
    title,
    body,
    action,
}: {
    title: string;
    body: string;
    action?: () => void;
}) {
    return (
        <div className="empty-state">
            <FolderKanban size={20} />
            <h3>{title}</h3>
            <p>{body}</p>
            {action && (
                <Button variant="outline" className="mt-4" onClick={action}>
                    <Plus size={14} /> Create project
                </Button>
            )}
        </div>
    );
}
