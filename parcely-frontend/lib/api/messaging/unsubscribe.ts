'use server';

import { apiFetch } from "@/lib/api.server";
import type { ActionResult } from "@/types/messaging";

export async function unsubscribe(token: string): Promise<ActionResult> {
    const response = await apiFetch(`/messaging/unsubscribe/${encodeURIComponent(token)}/`, {
        method: "POST",
    });
    return response.ok ? null : { error: "Could not unsubscribe you. Try again." };
}
