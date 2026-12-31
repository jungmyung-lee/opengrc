"use client";

import { ArrowDownToLine, Building2, CircleHelp } from "lucide-react";
import type { DemoData } from "@/lib/domain";
import { Button } from "@/components/ui/button";

export function SettingsPage({
    org,
    onReset,
}: {
    org: DemoData["organizations"][number];
    onReset?: () => void;
}) {
    return (
        <div className="settings-grid">
            <section className="panel settings-card">
                <span className="settings-icon">
                    <Building2 size={18} />
                </span>
                <h2>Organization settings</h2>
                <p>Current tenant context for this browser session.</p>
                <div className="setting-row">
                    <span>Organization</span>
                    <b>{org.name}</b>
                </div>
                <div className="setting-row">
                    <span>Workspace mode</span>
                    <b>{onReset ? "Local synthetic demo" : "Django session"}</b>
                </div>
                <div className="setting-row">
                    <span>Data persistence</span>
                    <b>{onReset ? "Browser local storage" : "Server"}</b>
                </div>
            </section>
            {onReset && (
                <>
                    <section className="panel settings-card">
                        <span className="settings-icon amber">
                            <ArrowDownToLine size={18} />
                        </span>
                        <h2>Demo data</h2>
                        <p>
                            Reset local changes and restore the original
                            demonstration records.
                        </p>
                        <Button variant="outline" onClick={onReset}>
                            Reset demo data
                        </Button>
                        <small className="settings-help">
                            Reset runs locally and does not contact a server.
                        </small>
                    </section>
                    <section className="panel settings-card">
                        <span className="settings-icon blue">
                            <CircleHelp size={18} />
                        </span>
                        <h2>Future API integration</h2>
                        <p>
                            UI components use typed domain records. Replace the
                            isolated mock store with API-backed query services
                            when endpoint contracts are ready.
                        </p>
                    </section>
                </>
            )}
        </div>
    );
}
