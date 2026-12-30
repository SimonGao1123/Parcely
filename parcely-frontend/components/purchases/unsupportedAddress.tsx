import { countryName } from "@/lib/countries";
import type { PurchasedSubscription } from "@/types/purchases";
import { shippingIssue } from "./format";

// Tells the buyer that their subscription ships somewhere the store has since dropped.
// Sits above whatever that page offers for changing it.
export default function UnsupportedAddress({ subscription }: { subscription: PurchasedSubscription }) {
    if (shippingIssue(subscription) !== "unsupported") return null;
    return (
        <p className="text-sm text-amber-700">
            This store no longer ships to {countryName(subscription.shipping_address!.country)}. Choose
            another address.
        </p>
    );
}
