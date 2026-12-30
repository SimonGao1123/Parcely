'use client';

import { useState } from "react";
import Button from "@/components/button";
import { COUNTRIES, countryName } from "@/lib/countries";

// Which countries a storefront ships to. None is a real answer: the store doesn't ship,
// and buyers aren't asked for an address.
export default function CountrySelector({
    value,
    onChange,
}: {
    value: string[];
    onChange: (countries: string[]) => void;
}) {
    const [search, setSearch] = useState("");

    const query = search.trim().toLowerCase();
    const matches = COUNTRIES.filter(
        ({ code, name }) => name.toLowerCase().includes(query) || code.toLowerCase() === query,
    );
    const toggle = (code: string) =>
        onChange(value.includes(code) ? value.filter((entry) => entry !== code) : [...value, code]);

    return (
        <fieldset className="flex flex-col gap-2">
            <legend className="text-sm font-medium text-stone-700">Ships to</legend>
            <span className="text-xs text-stone-500">
                Buyers must choose an address in one of these countries at checkout. Leave empty if you
                don&apos;t ship anything, and they won&apos;t be asked for one.
            </span>

            {value.length > 0 && (
                <div className="flex flex-wrap gap-2">
                    {value.map((code) => (
                        <Button
                            key={code}
                            variant="chip"
                            active
                            onClick={() => toggle(code)}
                            aria-label={`Remove ${countryName(code)}`}
                        >
                            {countryName(code)} ✕
                        </Button>
                    ))}
                </div>
            )}

            <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                // Enter would otherwise submit the settings form around this.
                onKeyDown={(event) => {
                    if (event.key === "Enter") event.preventDefault();
                }}
                placeholder="Search countries"
                aria-label="Search countries"
                className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-800 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none"
            />
            <ul className="flex max-h-48 flex-col overflow-y-auto rounded-lg border border-stone-200 bg-white py-1">
                {matches.map(({ code, name }) => (
                    <li key={code}>
                        <label className="flex cursor-pointer items-center gap-2 px-3 py-1 text-sm text-stone-800 hover:bg-stone-50">
                            <input
                                type="checkbox"
                                checked={value.includes(code)}
                                onChange={() => toggle(code)}
                            />
                            {name}
                        </label>
                    </li>
                ))}
                {matches.length === 0 && (
                    <li className="px-3 py-1 text-sm text-stone-500">No country matches.</li>
                )}
            </ul>
        </fieldset>
    );
}
