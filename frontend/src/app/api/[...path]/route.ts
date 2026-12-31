// The upstream origin is server configuration. Never derive it from a request.
async function proxy(request: Request) {
    const origin = process.env.DJANGO_API_ORIGIN;
    if (!origin) return new Response(null, { status: 503 });
    const url = new URL(request.url);
    const upstream = new URL(origin);
    if (
        !["http:", "https:"].includes(upstream.protocol) ||
        upstream.username ||
        upstream.password ||
        upstream.pathname !== "/" ||
        upstream.search ||
        upstream.hash
    ) {
        return new Response(null, { status: 503 });
    }
    upstream.pathname = url.pathname;
    upstream.search = url.search;
    const headers = new Headers();
    for (const name of [
        "accept",
        "content-type",
        "cookie",
        "origin",
        "referer",
        "x-csrftoken",
    ]) {
        const value = request.headers.get(name);
        if (value) headers.set(name, value);
    }
    try {
        const options: RequestInit & { duplex: "half" } = {
            method: request.method,
            headers,
            body: request.body,
            duplex: "half",
            signal: request.signal,
            cache: "no-store",
            redirect: "manual",
        };
        const result = await fetch(upstream, options);
        const outgoing = new Headers({ "Cache-Control": "private, no-store" });
        for (const name of [
            "content-type",
            "content-disposition",
            "retry-after",
        ]) {
            const value = result.headers.get(name);
            if (value) outgoing.set(name, value);
        }
        // A response may rotate both the session and CSRF cookies.
        for (const cookie of result.headers.getSetCookie())
            outgoing.append("set-cookie", cookie);
        return new Response(result.body, {
            status: result.status,
            headers: outgoing,
        });
    } catch {
        return new Response(null, { status: 502 });
    }
}

export {
    proxy as GET,
    proxy as HEAD,
    proxy as POST,
    proxy as PUT,
    proxy as PATCH,
    proxy as DELETE,
};
