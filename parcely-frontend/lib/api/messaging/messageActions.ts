'use server';

import { refresh } from "next/cache";
import { apiFetch } from "@/lib/api.server";
import { errorFrom } from "@/lib/api/formatErrors";
import type { ActionResult } from "@/types/messaging";
import { buyerHeaders } from "../checkout/buyerSession";

export type MessageInput = { subject: string; body: string; saved_email_id?: number };

export async function messageBuyer(
    storefrontSlug: string,
    customerId: number,
    input: MessageInput,
): Promise<ActionResult> {
    const response = await apiFetch(
        `/storefronts/${storefrontSlug}/emails/conversations/${customerId}/`,
        { method: "POST", body: JSON.stringify(input) },
    );
    if (!response.ok) return { error: await errorFrom(response, "Could not send your message.") };
    refresh();
    return null;
}

export async function messageSeller(
    storefrontSlug: string,
    input: MessageInput,
): Promise<ActionResult> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/purchases/messages/`, {
        method: "POST",
        headers: await buyerHeaders(storefrontSlug, "purchases"),
        body: JSON.stringify(input),
    });
    if (!response.ok) return { error: await errorFrom(response, "Could not send your message.") };
    refresh();
    return null;
}

export async function markConversationRead(storefrontSlug: string, customerId: number) {
    const response = await apiFetch(
        `/storefronts/${storefrontSlug}/emails/conversations/${customerId}/read/`,
        { method: "POST" },
    );
    // Drops the cached inbox, which still shows it unread.
    if (response.ok) refresh();
}
