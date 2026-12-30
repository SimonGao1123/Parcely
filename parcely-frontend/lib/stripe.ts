import type { Stripe } from "@stripe/stripe-js";
// /pure rather than the package root, which injects Stripe's script on import and so
// would load it for every visitor instead of only those entering an address.
import { loadStripe } from "@stripe/stripe-js/pure";

let promise: Promise<Stripe | null> | null = null;

// The platform's own key. The only element on our pages collects an address and touches
// no seller's account, so no connected account is named.
export function getStripe(): Promise<Stripe | null> | null {
    const key = process.env.NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY;
    if (!key) return null;
    promise ??= loadStripe(key, {
        // Stripe's test-mode toolbar expects a payment form and throws without one.
        developerTools: { assistant: { enabled: false } },
    });
    // Not kept if it fails, so opening the form again tries again.
    promise.catch(() => {
        promise = null;
    });
    return promise;
}
