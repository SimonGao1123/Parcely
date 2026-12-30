import { addressLines } from "@/lib/address";
import type { ShippingAddress } from "@/types/address";

// Where a payment or subscription ships. Shown whenever the record has an address, even
// if the store has since stopped shipping.
export default function ShipsTo({ address }: { address: ShippingAddress }) {
    return (
        <p className="text-sm break-words opacity-70">
            Ships to {[address.name, ...addressLines(address), address.phone].filter(Boolean).join(", ")}
        </p>
    );
}
