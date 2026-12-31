import { afterEach, describe, it, expect, vi } from "vitest";
import { createTransport } from "./http";
import { djangoClient } from "./client";
import { POST } from "@/app/api/[...path]/route";

afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
});
describe("same-origin transport", () => {
    const origin = "https://workspace.test";
    const path = "/api/test-only/";
    function setup() {
        vi.stubGlobal("window", { location: { origin } });
        vi.stubGlobal("document", { cookie: "" });
        const send = vi.fn<typeof fetch>();
        vi.stubGlobal("fetch", send);
        return send;
    }
    it("bootstraps CSRF and reads a rotated token on the next write", async () => {
        const send = setup();
        send.mockImplementationOnce(async () => {
            document.cookie = "another=a; csrftoken=first";
            return new Response(null, { status: 204 });
        }).mockImplementation(async () => new Response(null, { status: 204 }));
        const http = createTransport(path);
        await http.send(path, { method: "POST" });
        document.cookie = "csrftoken=second";
        await http.send(path, { method: "PATCH" });
        expect(send).toHaveBeenCalledTimes(3);
        for (const [index, token] of [
            [1, "first"],
            [2, "second"],
        ] as const) {
            const options = send.mock.calls[index][1]!;
            expect(options.credentials).toBe("same-origin");
            expect(new Headers(options.headers).get("X-CSRFToken")).toBe(token);
        }
    });
    it("refuses off-origin paths, missing CSRF and unconfigured operations without fetching", async () => {
        const send = setup();
        const http = createTransport();
        await expect(
            http.send("https://outside.test/api/" as typeof path),
        ).rejects.toMatchObject({ status: 400 });
        await expect(http.send(path, { method: "POST" })).rejects.toMatchObject(
            { status: 403 },
        );
        await expect(djangoClient().session()).rejects.toMatchObject({
            status: 503,
        });
        expect(send).not.toHaveBeenCalled();
    });
    it.each([400, 401, 403, 404, 500])(
        "preserves failure %i and hides raw server output",
        async (status) => {
            setup().mockResolvedValue(new Response("private", { status }));
            await expect(createTransport().send(path)).rejects.toMatchObject({
                status,
                message: expect.not.stringContaining("private"),
            });
        },
    );
    it("keeps the request path, origin, cookies and multiple Set-Cookie headers", async () => {
        const send = setup();
        vi.stubEnv("DJANGO_API_ORIGIN", "http://web:8000");
        const headers = new Headers();
        headers.append("set-cookie", "sessionid=fake; HttpOnly");
        headers.append("set-cookie", "csrftoken=demo");
        send.mockResolvedValue(new Response(null, { headers, status: 204 }));
        const result = await POST(
            new Request(origin + path + "?page=1", {
                method: "POST",
                headers: {
                    cookie: "sessionid=fake",
                    origin,
                    "x-csrftoken": "demo",
                },
            }),
        );
        const [url, options] = send.mock.calls[0];
        expect(String(url)).toBe("http://web:8000/api/test-only/?page=1");
        expect(new Headers(options!.headers).get("cookie")).toBe(
            "sessionid=fake",
        );
        expect(new Headers(options!.headers).get("origin")).toBe(origin);
        expect(result.headers.getSetCookie()).toEqual(headers.getSetCookie());
    });
});
