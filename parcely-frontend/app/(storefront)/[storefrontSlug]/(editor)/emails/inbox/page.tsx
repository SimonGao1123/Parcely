import Link from "next/link";
import EmailsFrame from "@/app/(storefront)/_components/editor/emails/emailsFrame";
import { requireStorefrontOwner } from "@/app/(storefront)/_components/editor/requireOwner";
import LocalTime from "@/components/messaging/localTime";
import Pager, { pageParam } from "@/components/purchases/pager";
import { getConversations } from "@/lib/api/messaging/getMessaging";

export default async function InboxPage({
    params,
    searchParams,
}: {
    params: Promise<{ storefrontSlug: string }>;
    searchParams: Promise<{ page?: string | string[] }>;
}) {
    const [{ storefrontSlug }, query] = await Promise.all([params, searchParams]);
    const page = pageParam(query.page);
    const [, conversations] = await Promise.all([
        requireStorefrontOwner(storefrontSlug),
        getConversations(storefrontSlug, page),
    ]);
    const base = `/${storefrontSlug}/emails/inbox`;

    return (
        <EmailsFrame storefrontSlug={storefrontSlug} active="inbox">
            {conversations.results.length === 0 ? (
                <p className="rounded-lg border border-dashed border-stone-300 px-4 py-8 text-center text-sm text-stone-500">
                    No messages yet. To write to a buyer, open{" "}
                    <Link href={`/${storefrontSlug}/orders?view=customers`} className="underline hover:text-stone-800">
                        your customers
                    </Link>
                    .
                </p>
            ) : (
                <ul className="flex flex-col divide-y divide-stone-200 rounded-lg border border-stone-200 bg-white">
                    {conversations.results.map((conversation) => (
                        <li key={conversation.customer.id}>
                            <Link
                                href={`${base}/${conversation.customer.id}`}
                                className="flex items-center gap-3 px-4 py-3 hover:bg-stone-50"
                            >
                                <span className="flex min-w-0 flex-1 flex-col">
                                    <span
                                        className={`truncate text-sm text-stone-900 ${conversation.unread_count ? "font-semibold" : ""}`}
                                    >
                                        {conversation.customer.email}
                                    </span>
                                    <span className="truncate text-xs text-stone-500">
                                        {conversation.last_direction === "to_buyer" && "You: "}
                                        {conversation.last_subject}
                                    </span>
                                </span>
                                {conversation.unread_count > 0 && (
                                    <span className="rounded-full bg-sky-100 px-2 py-0.5 text-xs font-medium text-sky-800">
                                        {conversation.unread_count} new
                                    </span>
                                )}
                                <span className="text-xs text-stone-500">
                                    <LocalTime iso={conversation.last_at} />
                                </span>
                            </Link>
                        </li>
                    ))}
                </ul>
            )}
            <Pager data={conversations} page={page} hrefFor={(next) => `${base}?page=${next}`} />
        </EmailsFrame>
    );
}
