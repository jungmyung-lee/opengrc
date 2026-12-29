export class ApiError extends Error {
    constructor(
        readonly status: number,
        message?: string,
    ) {
        super(
            message ??
                (
                    {
                        400: "Check the form and try again.",
                        401: "Your session has expired. Sign in again.",
                        403: "You don’t have permission to do that.",
                        404: "The requested record is unavailable.",
                        409: "This record has changed. Refresh and try again.",
                        429: "Too many requests. Please try again later.",
                    } as Record<number, string>
                )[status] ??
                "The service is unavailable. Please try again.",
        );
    }
}
export const errorText = (error: unknown) =>
    error instanceof ApiError
        ? error.message
        : "Something went wrong. Please try again.";

type ApiPath = `/api/${string}`;
type Options = Pick<RequestInit, "body" | "headers" | "signal"> & {
    method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
};
function csrfToken() {
    const cookie = document.cookie
        .split(";")
        .map((c) => c.trim())
        .find((c) => c.startsWith("csrftoken="));
    return cookie?.slice("csrftoken=".length);
}

export function createTransport(csrfBootstrap?: ApiPath) {
    async function send(
        path: ApiPath,
        options: Options = {},
    ): Promise<Response> {
        const url = new URL(path, window.location.origin);
        if (
            url.origin !== window.location.origin ||
            !url.pathname.startsWith("/api/")
        ) {
            throw new ApiError(400, "Expected a same-origin API path.");
        }
        const headers = new Headers(options.headers);
        if (!headers.has("Accept")) headers.set("Accept", "application/json");
        if (options.method && options.method !== "GET") {
            if (!csrfToken() && csrfBootstrap)
                await send(csrfBootstrap, { signal: options.signal });
            // Read again before each write because Django rotates tokens on login.
            const token = csrfToken();
            if (!token)
                throw new ApiError(
                    403,
                    "Unable to initialize CSRF protection. Refresh and try again.",
                );
            headers.set("X-CSRFToken", token);
        }
        let response: Response;
        try {
            response = await fetch(url, {
                ...options,
                headers,
                credentials: "same-origin",
                mode: "same-origin",
                cache: "no-store",
                redirect: "manual",
            });
        } catch (error) {
            if (options.signal?.aborted) throw error;
            throw new ApiError(
                0,
                "Cannot reach the server. Check your connection and retry.",
            );
        }
        if (
            response.type === "opaqueredirect" ||
            [301, 302, 303, 307, 308].includes(response.status)
        ) {
            throw new ApiError(401);
        }
        if (!response.ok) throw new ApiError(response.status);
        return response;
    }
    return {
        send,
        async json<T>(
            path: ApiPath,
            decode: (body: unknown) => T,
            options?: Options,
        ): Promise<T> {
            const response = await send(path, options);
            try {
                return decode(await response.json());
            } catch {
                throw new ApiError(
                    502,
                    "The server returned an unexpected response.",
                );
            }
        },
    };
}
export type Transport = ReturnType<typeof createTransport>;
