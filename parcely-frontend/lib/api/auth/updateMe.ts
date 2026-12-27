'use server';

import { refresh, revalidatePath } from "next/cache";
import { apiFetch } from "@/lib/api.server";
import { errorFrom } from "@/lib/api/formatErrors";
import type { Currency } from "@/types/storefront";

// Only what MeUpdateSerializer accepts. Name, email and picture are synced from
// Clerk, so they are edited through UserProfile, not here.
export type UpdateMeInput = {
    currency?: Currency;
};

export async function updateMe(input: UpdateMeInput): Promise<{ error: string } | void> {
    const response = await apiFetch("/accounts/me/", {
        method: "PATCH",
        body: JSON.stringify(input),
    });

    if (!response.ok) {
        return { error: await errorFrom(response, "Failed to save your settings.") };
    }

    // The currency is the seller's, so every price in every storefront they own
    // is formatted with it - purge from the root rather than per storefront.
    if (input.currency !== undefined) {
        revalidatePath("/", "layout");
    }

    refresh();
}
