import type { ProjectType, Rating } from "@/lib/project-types";

// Local examples only. These objects do not specify the Django JSON representation.
const standard: Rating[] = [
    { rank: 1, label: "Low", tone: "low" },
    { rank: 2, label: "Moderate", tone: "medium" },
    { rank: 3, label: "High", tone: "high" },
    { rank: 4, label: "Critical", tone: "critical" },
];
const base = {
    organizationId: "org-kestrel",
    labels: {
        risk: "Risk",
        control: "Control",
        rating: "Risk rating",
        round: "Testing round",
    },
    ratings: standard,
    rounds: ["Initial review", "Follow-up"],
};
export const mockTypes: ProjectType[] = [
    {
        ...base,
        id: "proc",
        name: "Procurement audit",
        fields: [
            { key: "unit", kind: "text", label: "Purchasing unit" },
            {
                key: "limit",
                kind: "number",
                min: 0,
                label: "Approval threshold",
            },
        ],
    },
    {
        ...base,
        id: "finance",
        name: "Financial audit",
        rounds: ["Interim", "Year end"],
        fields: [
            { key: "ledger", kind: "text", label: "Ledger code" },
            { key: "cutoff", kind: "date", label: "Cut-off date" },
        ],
    },
    {
        ...base,
        id: "it",
        name: "IT audit",
        labels: {
            risk: "Threat",
            control: "Safeguard",
            rating: "Exposure",
            round: "Test cycle",
        },
        ratings: [
            { rank: 1, label: "Limited", tone: "low" },
            { rank: 2, label: "Elevated", tone: "medium" },
            { rank: 3, label: "Severe", tone: "critical" },
        ],
        rounds: ["Baseline", "Remediation", "Retest"],
        fields: [
            {
                key: "system",
                label: "System name",
                kind: "text",
                required: true,
            },
            {
                key: "environment",
                kind: "choice",
                label: "Environment",
                options: ["Production", "Staging", "Development"],
            },
        ],
    },
    {
        ...base,
        id: "vendor",
        name: "Vendor audit",
        fields: [{ key: "supplier", kind: "text", label: "Supplier" }],
    },
    {
        ...base,
        id: "operations",
        organizationId: "org-northstar",
        name: "Operations audit",
        labels: {
            ...base.labels,
            risk: "Failure mode",
            control: "Quality check",
        },
        fields: [{ key: "site", kind: "text", label: "Production site" }],
    },
];
