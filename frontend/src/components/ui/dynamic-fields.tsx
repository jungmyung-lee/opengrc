import { Input } from "./input";
import type { Field, Values } from "@/lib/project-types";

export function DynamicFields({ fields }: { fields: Field[] }) {
    return fields.map((field) => {
        const input = { name: "custom-" + field.key, required: field.required };
        return (
            <label key={field.key}>
                {field.label}
                {field.required ? " *" : ""}
                {field.kind === "choice" ? (
                    <select {...input}>
                        <option value="">Choose an option</option>
                        {field.options.map((value) => (
                            <option key={value}>{value}</option>
                        ))}
                    </select>
                ) : (
                    <Input
                        {...input}
                        type={field.kind}
                        min={field.kind === "number" ? field.min : undefined}
                        step={field.kind === "number" ? "any" : undefined}
                    />
                )}
            </label>
        );
    });
}
export function readFields(fields: Field[], form: FormData) {
    const values: Values = {};
    for (const field of fields) {
        const value = String(form.get("custom-" + field.key) ?? "").trim();
        if (value)
            values[field.key] = field.kind === "number" ? Number(value) : value;
    }
    return values;
}
