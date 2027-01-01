import type { PurchasedSubscription, Receipt } from "@/types/purchases";

export type CustomerRef = { id: number; email: string };

// The dispute fields are the seller's alone. The status is Stripe's own, null if there never
// was one.
export type SellerReceipt = Receipt & {
    customer: CustomerRef;
    dispute_status: string | null;
    dispute_due_by: string | null;
    stripe_url: string | null; // null for a $0 trial, which has no payment in Stripe
};
export type SellerSubscription = PurchasedSubscription & { customer: CustomerRef };

// Mirrors SellerCustomerSerializer. The counts are for this storefront, except
// seller_live_subscription_count, which spans every store the seller owns -
// that is how many a removal cancels.
export type SellerCustomer = {
    id: number;
    email: string;
    created_at: string;
    blocked_at: string | null;
    payment_count: number;
    total_spent_cents: number;
    live_subscription_count: number;
    seller_live_subscription_count: number;
};
