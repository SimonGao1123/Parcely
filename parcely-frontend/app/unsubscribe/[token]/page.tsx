import { notFound } from "next/navigation";
import { apiFetch } from "@/lib/api.server";
import UnsubscribeButton from "./unsubscribeButton";

// Opening this changes nothing: mail scanners follow links, so it takes a press.
export default async function UnsubscribePage({ params }: { params: Promise<{ token: string }> }) {
    // Signed tokens contain colons, which can arrive percent-encoded.
    const token = decodeURIComponent((await params).token);
    const response = await apiFetch(`/messaging/unsubscribe/${encodeURIComponent(token)}/`);
    if (response.status === 404) notFound();
    if (!response.ok) throw new Error("Could not load this unsubscribe link.");
    const { email, unsubscribed }: { email: string; unsubscribed: boolean } = await response.json();

    return (
        <main className="mx-auto flex w-full max-w-md flex-col gap-4 px-6 py-24 text-stone-800">
            <h1 className="text-xl font-semibold">Unsubscribe</h1>
            <UnsubscribeButton token={token} email={email} unsubscribed={unsubscribed} />
        </main>
    );
}
