import { it, expect, describe } from "vitest";
import { mockTypes } from "./api/mock-types";
import { seed } from "./domain";
import {
    type ProjectDraft,
    typeFor,
    ratingFor,
    validateConfiguration,
} from "./project-types";

describe("ProjectType configuration", () => {
    const itType = mockTypes.find((t) => t.id === "it")!;
    const draft = {
        name: "Access",
        typeId: "it",
        start: "",
        end: "",
        customFields: { system: "Directory" },
    };
    it("keeps rank labels specific to the project type and organization", () => {
        expect(ratingFor(mockTypes[0], 3)?.label).toBe("High");
        expect(ratingFor(itType, 3)?.label).toBe("Severe");
        expect(
            typeFor(mockTypes, { ...seed.projects[0], typeId: "operations" }),
        ).toBeUndefined();
        for (const p of seed.projects)
            expect(typeFor(mockTypes, p)).toBeDefined();
    });
    it("checks required fields, options, rounds and rank membership", () => {
        expect(validateConfiguration(itType, draft)).toBeUndefined();
        const invalid: Partial<ProjectDraft>[] = [
            { rating: 4 },
            { round: "Year end" },
            { customFields: {} },
            { customFields: { system: "Directory", environment: "Invalid" } },
            { customFields: { ...draft.customFields, ledger: "old" } },
        ];
        for (const changes of invalid) {
            expect(
                validateConfiguration(itType, { ...draft, ...changes }),
            ).toBeTruthy();
        }
    });
});
