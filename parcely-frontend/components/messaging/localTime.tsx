'use client';

import { useSyncExternalStore } from "react";

const subscribe = () => () => {};

// The server doesn't know the viewer's timezone, so it renders UTC and says so. The
// browser swaps in local time once it hydrates.
export default function LocalTime({ iso }: { iso: string }) {
    const text = useSyncExternalStore(
        subscribe,
        () => format(iso),
        () => `${format(iso, "UTC")} UTC`,
    );
    return <time dateTime={iso}>{text}</time>;
}

function format(iso: string, timeZone?: string) {
    return new Intl.DateTimeFormat("en-US", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone,
    }).format(new Date(iso));
}
