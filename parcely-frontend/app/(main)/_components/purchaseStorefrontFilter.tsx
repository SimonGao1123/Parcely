import Image from "next/image";
import Link from "next/link";
import type { PurchasedStorefront } from "@/types/purchases";

// Narrows the platform Purchases list to one store. Each choice is a link, so the
// filter lives in the URL and survives switching between Subscriptions and Orders.
export default function PurchaseStorefrontFilter({
    storefronts,
    active,
    hrefFor,
}: {
    storefronts: PurchasedStorefront[];
    active: string | null;
    hrefFor: (storefront: string | null) => string;
}) {
    return (
        <nav aria-label="Filter by store" className="flex flex-wrap gap-2">
            <Choice href={hrefFor(null)} active={active === null} label="All stores" />
            {storefronts.map((storefront) => (
                <Choice
                    key={storefront.slug}
                    href={hrefFor(storefront.slug)}
                    active={active === storefront.slug}
                    label={storefront.title}
                    logo={storefront.logo_image?.url ?? null}
                />
            ))}
        </nav>
    );
}

function Choice({
    href,
    active,
    label,
    logo,
}: {
    href: string;
    active: boolean;
    label: string;
    // undefined for "All stores", which has no thumbnail; null for a store without a logo
    logo?: string | null;
}) {
    return (
        <Link
            href={href}
            aria-current={active ? "page" : undefined}
            className={`flex items-center gap-2 rounded-lg border py-1.5 pr-3 text-sm transition-colors ${
                logo === undefined ? "pl-3" : "pl-1.5"
            } ${
                active
                    ? "border-stone-800 bg-stone-800 text-stone-50"
                    : "border-stone-300 bg-white text-stone-700 hover:border-stone-500"
            }`}
        >
            {logo !== undefined &&
                (logo ? (
                    // blob urls are presigned and expire, so they can't be optimized/cached
                    <Image
                        src={logo}
                        alt=""
                        width={28}
                        height={28}
                        unoptimized
                        className="size-7 rounded-md object-cover"
                    />
                ) : (
                    <span
                        aria-hidden
                        className="flex size-7 items-center justify-center rounded-md bg-stone-200 text-xs font-semibold text-stone-600"
                    >
                        {label.charAt(0).toUpperCase()}
                    </span>
                ))}
            <span className="max-w-40 truncate">{label}</span>
        </Link>
    );
}
