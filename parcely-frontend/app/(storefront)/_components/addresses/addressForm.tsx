'use client';

import { useEffect, useState, useTransition } from "react";
import { AddressElement, Elements, useElements } from "@stripe/react-stripe-js";
import Button from "@/components/button";
import { saveAddress } from "@/lib/api/addresses/addressActions";
import { getStripe } from "@/lib/stripe";
import type { Address } from "@/types/address";
import type { BuyerPurpose } from "@/types/checkout";
import type { StorefrontStyle } from "@/types/storefront";
import { PRIMARY_CLASS, PRIMARY_STYLE } from "../checkout/themedStyles";

const LOAD_ERROR = "The address form didn't load. Refresh and try again.";

type AddressFormProps = {
    storefrontSlug: string;
    purpose: BuyerPurpose;
    countries: string[];
    style: StorefrontStyle;
    // Set when editing.
    address?: Address;
    // The buyer's first address becomes the default whatever they tick.
    isFirst: boolean;
    // Saved, and waiting for the page to have the new list.
    refreshing: boolean;
    onSaved: (address: Address) => void;
    // Absent when there is no list to go back to.
    onCancel?: () => void;
};

// The fields are Stripe's Address Element, for its per-country layout and validation.
// Everything around them is ours, and so is the address: it is saved to our backend,
// which checks it again, and Stripe is never sent it.
export default function AddressForm(props: AddressFormProps) {
    const { style } = props;
    const [stripe] = useState(getStripe);
    const [failed, setFailed] = useState(false);

    // Elements ignores a script that never loads (blocked, offline) and would leave empty
    // fields with no explanation.
    useEffect(() => {
        stripe?.catch(() => setFailed(true));
    }, [stripe]);

    if (failed) return <p className="text-sm text-red-600">{LOAD_ERROR}</p>;
    if (!stripe) {
        return <p className="text-sm text-red-600">Addresses can&apos;t be entered right now.</p>;
    }

    return (
        <Elements
            stripe={stripe}
            options={{
                // The fields are in Stripe's iframe, out of reach of the --sf-* variables.
                appearance: {
                    theme: "stripe",
                    variables: {
                        colorBackground: style.background_color,
                        colorText: style.font_color,
                        colorPrimary: style.font_color,
                        fontFamily: `${style.font_family}, system-ui, sans-serif`,
                        borderRadius: "8px",
                    },
                },
            }}
        >
            <Fields {...props} />
        </Elements>
    );
}

function Fields({
    storefrontSlug,
    purpose,
    countries,
    address,
    isFirst,
    refreshing,
    onSaved,
    onCancel,
}: AddressFormProps) {
    const elements = useElements();
    const [ready, setReady] = useState(false);
    const [isDefault, setIsDefault] = useState(address?.is_default ?? false);
    const [error, setError] = useState<string | null>(null);
    const [saving, startTransition] = useTransition();
    const pending = saving || refreshing;

    // A default is only ever moved, never unset, so there is always one to preselect.
    const lockDefault = isFirst || Boolean(address?.is_default);
    const googleKey = process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY;

    const save = () =>
        startTransition(async () => {
            setError(null);
            const element = elements?.getElement(AddressElement);
            if (!element) return;

            try {
                // Also what makes the element show its own messages under incomplete fields.
                const { complete, value } = await element.getValue();
                if (!complete) return;

                const result = await saveAddress(
                    storefrontSlug,
                    purpose,
                    {
                        name: value.name,
                        line1: value.address.line1,
                        line2: value.address.line2 ?? "",
                        city: value.address.city ?? "",
                        state: value.address.state ?? "",
                        postal_code: value.address.postal_code ?? "",
                        country: value.address.country,
                        phone: value.phone ?? "",
                        is_default: lockDefault || isDefault,
                    },
                    address?.id,
                );
                if ("error" in result) {
                    setError(result.error);
                    return;
                }
                onSaved(result.address);
            } catch {
                // Caught so that a dropped connection doesn't cost them what they typed.
                setError("Could not save. Try again.");
            }
        });

    return (
        <div className="flex flex-col gap-4">
            <AddressElement
                onReady={() => setReady(true)}
                onLoadError={() => setError(LOAD_ERROR)}
                options={{
                    mode: "shipping",
                    allowedCountries: countries,
                    fields: { phone: "always" },
                    validation: { phone: { required: "never" } },
                    // Used on its own, the element only suggests addresses with our own key.
                    ...(googleKey
                        ? { autocomplete: { mode: "google_maps_api" as const, apiKey: googleKey } }
                        : {}),
                    ...(address
                        ? {
                              defaultValues: {
                                  name: address.name,
                                  phone: address.phone || null,
                                  address: {
                                      line1: address.line1,
                                      line2: address.line2 || null,
                                      city: address.city || null,
                                      state: address.state || null,
                                      postal_code: address.postal_code || null,
                                      country: address.country,
                                  },
                              },
                          }
                        : {}),
                }}
            />

            <label className="flex items-center gap-2 text-sm">
                <input
                    type="checkbox"
                    checked={lockDefault || isDefault}
                    disabled={lockDefault}
                    onChange={(event) => setIsDefault(event.target.checked)}
                />
                Make this my default address
            </label>

            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}

            <div className="flex items-center gap-4">
                <Button
                    variant="unstyled"
                    onClick={save}
                    disabled={!ready || pending}
                    className={PRIMARY_CLASS}
                    style={PRIMARY_STYLE}
                >
                    {pending ? "Saving…" : "Save address"}
                </Button>
                {onCancel && (
                    <Button
                        variant="unstyled"
                        onClick={onCancel}
                        disabled={pending}
                        className="text-sm underline opacity-70 hover:opacity-100"
                    >
                        Cancel
                    </Button>
                )}
            </div>
        </div>
    );
}
