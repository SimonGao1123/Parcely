'use client';

import { useId, useState, useTransition } from "react";
import Button from "@/components/button";
import { makeDefaultAddress, removeAddress } from "@/lib/api/addresses/addressActions";
import { addressLines } from "@/lib/address";
import { countryName } from "@/lib/countries";
import type { Address, AddressBookData } from "@/types/address";
import AddressForm from "./addressForm";

const ACTION_CLASS = "underline opacity-70 hover:opacity-100";

// A buyer's saved addresses as cards: add, edit, remove, set the default. Given
// `children` it is also a picker, and they are drawn below the cards with the address
// chosen so far - hidden while the form is open, so nothing can be submitted with an
// address the buyer is in the middle of replacing.
export default function AddressBook({
    storefrontSlug,
    purpose,
    addresses,
    loadError,
    countries,
    style,
    initialId,
    children,
}: AddressBookData & {
    // Preselected instead of the default.
    initialId?: number;
    children?: (selected: Address | null) => React.ReactNode;
}) {
    const group = useId();
    const [chosenId, setChosenId] = useState(initialId);
    // savedOver is the list as it was when the form saved. The save answers before the page
    // has the new list, and closing the form in between would offer the old address, ready
    // to pay with. So the form stays up until a different list arrives.
    const [form, setForm] = useState<{ address?: Address; savedOver?: Address[] } | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [pending, startTransition] = useTransition();

    const picking = children !== undefined;
    const usable = addresses.filter((address) => countries.includes(address.country));
    // Derived rather than stored, so removing the chosen one falls back by itself. The
    // default sorts first.
    const selected = usable.find((address) => address.id === chosenId) ?? usable[0] ?? null;

    const run = (action: () => Promise<{ error: string } | null>) =>
        startTransition(async () => {
            setError(null);
            const result = await action();
            if (result) setError(result.error);
        });

    if (loadError) return <p className="text-sm text-red-600">{loadError}</p>;

    const refreshing = form?.savedOver === addresses;
    const formOpen = form !== null && (form.savedOver === undefined || refreshing);

    if (formOpen || addresses.length === 0) {
        return (
            <AddressForm
                key={form?.address?.id ?? "new"}
                storefrontSlug={storefrontSlug}
                purpose={purpose}
                countries={countries}
                style={style}
                address={form?.address}
                isFirst={addresses.length === 0}
                refreshing={refreshing}
                onSaved={(address) => {
                    setChosenId(address.id);
                    setForm({ ...form, savedOver: addresses });
                }}
                onCancel={addresses.length > 0 ? () => setForm(null) : undefined}
            />
        );
    }

    return (
        <div className="flex flex-col gap-3">
            <ul className="flex flex-col gap-2">
                {addresses.map((address) => {
                    const ships = countries.includes(address.country);
                    const inputId = `${group}-${address.id}`;
                    return (
                        <li
                            key={address.id}
                            className={`flex items-start gap-3 rounded-lg border px-3 py-3 text-sm ${
                                picking && selected?.id === address.id
                                    ? "border-current"
                                    : "border-current/15"
                            }`}
                        >
                            {picking && (
                                <input
                                    type="radio"
                                    id={inputId}
                                    name={group}
                                    className="mt-1"
                                    checked={selected?.id === address.id}
                                    disabled={!ships || pending}
                                    onChange={() => setChosenId(address.id)}
                                />
                            )}
                            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                                <label
                                    htmlFor={picking ? inputId : undefined}
                                    className={`flex flex-col ${ships ? "" : "opacity-50"}`}
                                >
                                    <span className="font-medium">
                                        {address.name}
                                        {address.is_default && (
                                            <span className="font-normal opacity-70"> · Default</span>
                                        )}
                                    </span>
                                    {addressLines(address).map((line, index) => (
                                        <span key={index} className="break-words opacity-70">{line}</span>
                                    ))}
                                    {address.phone && <span className="opacity-70">{address.phone}</span>}
                                </label>
                                {!ships && (
                                    <span>This store doesn&apos;t ship to {countryName(address.country)}.</span>
                                )}
                                <div className="flex flex-wrap gap-3">
                                    {/* The form only offers this store's countries, so it
                                        could not keep an address in another one. */}
                                    {ships && (
                                        <Button
                                            variant="unstyled"
                                            disabled={pending}
                                            onClick={() => setForm({ address })}
                                            className={ACTION_CLASS}
                                            aria-label={`Edit ${address.name}, ${address.line1}`}
                                        >
                                            Edit
                                        </Button>
                                    )}
                                    {!address.is_default && (
                                        <Button
                                            variant="unstyled"
                                            disabled={pending}
                                            onClick={() =>
                                                run(() => makeDefaultAddress(storefrontSlug, purpose, address.id))
                                            }
                                            className={ACTION_CLASS}
                                            aria-label={`Make default: ${address.name}, ${address.line1}`}
                                        >
                                            Make default
                                        </Button>
                                    )}
                                    <Button
                                        variant="unstyled"
                                        disabled={pending}
                                        onClick={() =>
                                            run(() => removeAddress(storefrontSlug, purpose, address.id))
                                        }
                                        className={ACTION_CLASS}
                                        aria-label={`Remove ${address.name}, ${address.line1}`}
                                    >
                                        Remove
                                    </Button>
                                </div>
                            </div>
                        </li>
                    );
                })}
            </ul>

            <Button
                variant="unstyled"
                disabled={pending}
                onClick={() => setForm({})}
                className={`self-start text-sm ${ACTION_CLASS}`}
            >
                Add new address
            </Button>

            {error && <p className="text-sm whitespace-pre-line text-red-600">{error}</p>}

            {children?.(selected)}
        </div>
    );
}
