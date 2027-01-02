import RichText from "@/components/richText";
import type { Message } from "@/types/messaging";
import LocalTime from "./localTime";

// One conversation, oldest first. Colours come from the text around it, so it sits on a
// themed storefront and on the seller's pages alike.
export default function MessageThread({
    messages,
    viewer,
    otherName,
}: {
    messages: Message[];
    viewer: "buyer" | "seller";
    otherName: string;
}) {
    const mine: Message["direction"] = viewer === "buyer" ? "to_seller" : "to_buyer";

    return (
        <ol className="flex flex-col gap-3">
            {messages.map((message) => (
                <li
                    key={message.id}
                    className={`flex max-w-[85%] flex-col gap-1 rounded-lg border px-4 py-3 ${
                        message.direction === mine ? "self-end border-current/30" : "self-start border-current/15"
                    }`}
                >
                    <span className="text-xs opacity-70">
                        {message.direction === mine ? "You" : otherName} · <LocalTime iso={message.created_at} />
                    </span>
                    <span className="font-medium break-words">{message.subject}</span>
                    <div className="text-sm break-words">
                        <RichText text={message.body} />
                    </div>
                    {/* It is still readable on the site; only the notification was lost. */}
                    {message.direction === mine && message.status === "failed" && (
                        <span className="text-xs text-red-600">The email notification could not be delivered.</span>
                    )}
                </li>
            ))}
        </ol>
    );
}
