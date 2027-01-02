'use server';

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { apiFetch } from "@/lib/api.server";
import { errorFrom } from "@/lib/api/formatErrors";
import type { ActionResult, EmailStyle } from "@/types/messaging";

export type DraftInput = {
    subject: string;
    body: string;
    style: EmailStyle;
    logo_image_id: number | null;
};

export type SavedEmailInput = DraftInput & { name: string };

export async function saveEmail(
    storefrontSlug: string,
    id: number | null,
    input: SavedEmailInput,
): Promise<{ error: string } | void> {
    const response = await apiFetch(
        `/storefronts/${storefrontSlug}/emails/saved/${id === null ? "" : `${id}/`}`,
        { method: id === null ? "POST" : "PATCH", body: JSON.stringify(input) },
    );
    if (!response.ok) return { error: await errorFrom(response, "Could not save this email.") };
    redirect(`/${storefrontSlug}/emails`);
}

export async function deleteSavedEmail(storefrontSlug: string, id: number): Promise<ActionResult> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/emails/saved/${id}/`, {
        method: "DELETE",
    });
    if (!response.ok) return { error: await errorFrom(response, "Could not delete this email.") };
    refresh();
    return null;
}

// Changes nothing, so it doesn't refresh.
export async function previewEmail(
    storefrontSlug: string,
    draft: DraftInput,
): Promise<{ subject: string; html: string } | { error: string }> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/emails/preview/`, {
        method: "POST",
        body: JSON.stringify(draft),
    });
    if (!response.ok) return { error: await errorFrom(response, "Could not load the preview.") };
    return response.json();
}

export async function sendTestEmail(
    storefrontSlug: string,
    draft: DraftInput,
): Promise<{ sent_to: string } | { error: string }> {
    const response = await apiFetch(`/storefronts/${storefrontSlug}/emails/test/`, {
        method: "POST",
        body: JSON.stringify(draft),
    });
    if (!response.ok) return { error: await errorFrom(response, "Could not send the test email.") };
    return response.json();
}
