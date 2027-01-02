import type { MediaBlob } from "@/types/blob";
import type { FontFamily } from "@/types/style";

// Mirrors EmailStyle in messaging/schema.py. Colours carry no alpha.
export type EmailStyle = {
    background_color: string;
    font_color: string;
    accent_color: string;
    font_family: FontFamily;
};

export type SavedEmail = {
    id: number;
    name: string;
    subject: string;
    body: string;
    style: EmailStyle;
    logo_image: MediaBlob | null;
    preview_html: string; // rendered by the backend, with stand-in names
    created_at: string;
    updated_at: string;
};

// `plan` set is a purchase email; `send_at` set is a mass email. Never both.
export type Campaign = {
    id: number;
    saved_email: { id: number; name: string };
    plan: number | null;
    send_at: string | null;
    audience_product: number | null; // null is everyone who bought from the store
    audience_product_name: string | null;
    is_active: boolean;
    started_at: string | null; // set once sending has begun, and then it can't change
    sent_count: number;
    failed_count: number;
    queued_count: number;
    created_at: string;
};

export type Message = {
    id: number;
    direction: "to_buyer" | "to_seller";
    subject: string;
    body: string;
    status: "queued" | "sending" | "sent" | "failed" | "skipped";
    read_at: string | null;
    created_at: string;
};

export type Conversation = {
    customer: { id: number; email: string };
    last_subject: string;
    last_direction: Message["direction"];
    last_at: string;
    unread_count: number;
};

export type SellerThread = { customer: Conversation["customer"]; messages: Message[] };
export type BuyerThread = { messages: Message[]; blocked: boolean };

export type ActionResult = { error: string } | null;
