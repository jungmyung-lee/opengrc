import { statusLabels } from "./domain";

export const format = (value: string) => statusLabels[value] ?? value;
export const shortDate = (value: string) =>
    !value
        ? "—"
        : new Date(`${value}T12:00:00`).toLocaleDateString("en-US", {
              month: "short",
              day: "numeric",
          });
