import { djangoClient } from "./client";
import { demoClient } from "./mock";

const mode = process.env.NEXT_PUBLIC_API_MODE ?? "mock";
export const api = mode === "mock" ? demoClient : djangoClient();
