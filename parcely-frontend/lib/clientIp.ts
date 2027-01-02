import { headers } from "next/headers";

// Each proxy in front of Next appends the address it saw, so count from the right. What's
// further left was sent by the visitor and can be made up.
const PROXIES = Number(process.env.TRUSTED_PROXY_COUNT ?? 1);

// Django limits requests per visitor, but all it sees is this server. The secret is what
// makes it believe the address, so neither may ever reach the browser.
export async function clientIpHeaders(): Promise<Record<string, string>> {
    const secret = process.env.INTERNAL_API_SECRET;
    const ip = (await headers()).get("x-forwarded-for")?.split(",").at(-PROXIES)?.trim();
    return secret && ip ? { "X-Internal-Secret": secret, "X-Client-IP": ip } : {};
}
