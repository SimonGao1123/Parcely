'use server';

import { refresh } from "next/cache";
import { apiFetch } from "@/lib/api.server";
import { errorFrom } from "@/lib/api/formatErrors";
import type { ActionResult } from "@/types/messaging";

// Omitted keys are left alone on an update. `send_now` has the backend use its own clock.
export type CampaignInput = {
    saved_email_id?: number;
    plan?: number;
    send_at?: string;
    send_now?: boolean;
    audience_product?: number | null;
    is_active?: boolean;
};

async function write(path: string, init: RequestInit, fallback: string): Promise<ActionResult> {
    const response = await apiFetch(path, init);
    // On failure too: it can mean the email has started sending since the page loaded.
    refresh();
    if (!response.ok) return { error: await errorFrom(response, fallback) };
    return null;
}

export async function createCampaign(storefrontSlug: string, input: CampaignInput) {
    return write(
        `/storefronts/${storefrontSlug}/emails/campaigns/`,
        { method: "POST", body: JSON.stringify(input) },
        "Could not set up this email.",
    );
}

export async function updateCampaign(storefrontSlug: string, id: number, input: CampaignInput) {
    return write(
        `/storefronts/${storefrontSlug}/emails/campaigns/${id}/`,
        { method: "PATCH", body: JSON.stringify(input) },
        "Could not change this email.",
    );
}

export async function deleteCampaign(storefrontSlug: string, id: number) {
    return write(
        `/storefronts/${storefrontSlug}/emails/campaigns/${id}/`,
        { method: "DELETE" },
        "Could not remove this email.",
    );
}

// How many buyers a mass email would reach right now.
export async function countAudience(
    storefrontSlug: string,
    productId: number | null,
): Promise<{ count: number } | { error: string }> {
    const response = await apiFetch(
        `/storefronts/${storefrontSlug}/emails/audience/${productId === null ? "" : `?product=${productId}`}`,
    );
    if (!response.ok) return { error: await errorFrom(response, "Could not count the recipients.") };
    return response.json();
}
