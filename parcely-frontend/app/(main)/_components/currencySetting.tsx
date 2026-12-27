'use client';

import { useState } from "react";
import Button from "@/components/button";
import { updateMe } from "@/lib/api/auth/updateMe";
import type { Currency } from "@/types/storefront";

const CURRENCIES: Currency[] = ["usd", "eur", "cad"];

type Props = {
    currency: Currency;
    locked: boolean;
};

// Seller-wide rather than per storefront: a buyer's Stripe Customer is shared
// across all of a seller's storefronts, and Stripe won't run that Customer's
// subscriptions in two currencies.
export default function CurrencySetting({ currency, locked }: Props) {
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const handleSelect = async (option: Currency) => {
        if (option === currency) return;
        setError(null);
        setSaving(true);
        const result = await updateMe({ currency: option });
        if (result?.error) setError(result.error);
        setSaving(false);
    };

    return (
        <section className="flex flex-col gap-3 rounded-lg border border-stone-300 bg-white px-5 py-4">
            <h2 className="text-lg font-medium text-stone-800">Currency</h2>

            <div className="flex flex-wrap items-center gap-2">
                {CURRENCIES.map((option) => (
                    <Button
                        key={option}
                        variant="chip"
                        active={currency === option}
                        disabled={locked || saving}
                        onClick={() => handleSelect(option)}
                    >
                        {option.toUpperCase()}
                    </Button>
                ))}
            </div>

            {locked ? (
                <p className="text-sm text-amber-700">
                    Locked: products in your storefronts already have plans. To change the
                    currency, delete every plan in every storefront first.
                </p>
            ) : (
                <p className="text-sm text-stone-600">
                    Every product in all of your storefronts is priced in this currency. It
                    can&apos;t be changed once any product in any storefront has a plan.
                </p>
            )}

            {error && (
                <p className="whitespace-pre-line rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                    {error}
                </p>
            )}
        </section>
    );
}
