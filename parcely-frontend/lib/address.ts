import { countryName } from "@/lib/countries";
import type { ShippingAddress } from "@/types/address";

// The address below the name, one entry per printed line, skipping whatever this
// country's addresses don't have.
export function addressLines(address: ShippingAddress): string[] {
    const region = [address.state, address.postal_code].filter(Boolean).join(" ");
    return [
        address.line1,
        address.line2,
        [address.city, region].filter(Boolean).join(", "),
        countryName(address.country),
    ].filter(Boolean);
}
