// Shown on the way back from Stripe. The webhook does the work, so the list below can be a
// moment behind.
export default function CardUpdatedNote() {
    return (
        <p className="rounded-lg border border-current/15 px-4 py-3 text-sm">
            Your new card is saved and will be used from now on. If a payment was overdue, we&apos;re
            trying it again. Refresh in a minute to see the result.
        </p>
    );
}
