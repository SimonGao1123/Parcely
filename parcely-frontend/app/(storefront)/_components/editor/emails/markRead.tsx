'use client';

import { useEffect } from "react";
import { markConversationRead } from "@/lib/api/messaging/messageActions";

// From an effect, so it happens when the seller opens the page and not when Next
// prefetches it.
export default function MarkRead({ storefrontSlug, customerId }: { storefrontSlug: string; customerId: number }) {
    useEffect(() => {
        void markConversationRead(storefrontSlug, customerId);
    }, [storefrontSlug, customerId]);
    return null;
}
