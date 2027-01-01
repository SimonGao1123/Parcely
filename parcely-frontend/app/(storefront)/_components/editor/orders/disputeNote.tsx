import { formatDate } from "@/components/purchases/format";
import type { SellerReceipt } from "@/types/dashboard";

// Where a buyer's complaint to their bank stands, in Stripe's statuses. The warning_* ones
// are an inquiry: the bank is asking, and no money has been taken yet.
function text({ dispute_status, dispute_due_by, kind }: SellerReceipt): string | null {
    const by = dispute_due_by ? ` by ${formatDate(dispute_due_by)}` : "";
    const renews =
        kind === "subscription" ? " The subscription keeps renewing unless you cancel it." : "";
    switch (dispute_status) {
        case null:
            return null;
        case "needs_response":
            return `The buyer disputed this with their bank. Respond${by} or you lose the money.${renews}`;
        case "warning_needs_response":
            return `The buyer's bank is asking about this payment. Respond${by}, or refund it, to avoid a dispute.`;
        case "under_review":
        case "warning_under_review":
            return "Disputed. The bank is reviewing your response.";
        case "won":
            return "Dispute won. You kept the money.";
        case "lost":
            return `Dispute lost. The money went back to the buyer.${renews}`;
        case "warning_closed":
            return "The bank's question about this payment is closed.";
        default:
            return "This payment was disputed.";
    }
}

export default function DisputeNote({ receipt }: { receipt: SellerReceipt }) {
    const note = text(receipt);
    if (!note) return null;
    const settled = ["won", "warning_closed", "prevented"].includes(receipt.dispute_status ?? "");
    return (
        <p className={`text-sm ${settled ? "text-stone-600" : "text-amber-700"}`}>
            {note}
            {receipt.stripe_url && (
                <>
                    {" "}
                    <a href={receipt.stripe_url} target="_blank" rel="noreferrer" className="font-medium underline">
                        Open in Stripe
                    </a>
                </>
            )}
        </p>
    );
}
