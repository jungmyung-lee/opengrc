"use client";

import { ActivityRow } from "@/components/ui/display";

export function HistoryPage() {
    return (
        <section className="panel history-panel">
            <div className="panel-heading">
                <div>
                    <h2>Recent activity</h2>
                    <p>
                        Read-only activity examples from connected synthetic
                        records
                    </p>
                </div>
            </div>
            <ActivityRow
                initials="JL"
                name="Jordan Lee"
                text="submitted AP-CTL-04 for sign-off"
                meta="FY26 Procurement & Payables Review · Today, 10:24 AM"
                tone="blue"
            />
            <ActivityRow
                initials="AM"
                name="Alex Morgan"
                text="updated a remediation action"
                meta="Accounts Payable Controls · Yesterday, 4:10 PM"
                tone="green"
            />
            <ActivityRow
                initials="SK"
                name="Sam Kim"
                text="switched the demo workspace to active review"
                meta="Employee Access Review · Jun 2, 2026"
                tone="amber"
            />
        </section>
    );
}
