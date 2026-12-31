import { existsSync } from "node:fs";
import { spawnSync } from "node:child_process";

const schema = "openapi.json";
const types = "src/lib/api/generated.d.ts";
const check = process.argv.includes("--check");

if (!existsSync(schema)) {
    if (check && !existsSync(types)) {
        console.log(
            "OpenAPI check deferred until frontend/openapi.json is supplied.",
        );
        process.exit(0);
    }
    console.error(
        "Provide the confirmed Django schema at frontend/openapi.json.",
    );
    process.exit(1);
}

if (check && !existsSync(types)) {
    console.error("Missing generated types. Run npm run api:generate.");
    process.exit(1);
}

// Use the same npm executable on Windows and Linux. Only fetch the generator
// once a backend schema is available.
const result = spawnSync(
    process.execPath,
    [
        process.env.npm_execpath,
        "exec",
        "--yes",
        "--package=openapi-typescript@7.13.0",
        "--",
        "openapi-typescript",
        schema,
        "--output",
        types,
        ...(check ? ["--check"] : []),
    ],
    { stdio: "inherit" },
);
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
