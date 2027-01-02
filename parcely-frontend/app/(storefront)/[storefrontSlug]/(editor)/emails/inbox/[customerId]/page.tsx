import Link from "next/link";
import { notFound } from "next/navigation";
import EmailsFrame from "@/app/(storefront)/_components/editor/emails/emailsFrame";
import MarkRead from "@/app/(storefront)/_components/editor/emails/markRead";
import { requireStorefrontOwner } from "@/app/(storefront)/_components/editor/requireOwner";
import MessageComposer from "@/components/messaging/messageComposer";
import MessageThread from "@/components/messaging/messageThread";
import { getSavedEmails, getSellerThread } from "@/lib/api/messaging/getMessaging";
import { messageBuyer } from "@/lib/api/messaging/messageActions";

export default async function ConversationPage({
    params,
}: {
    params: Promise<{ storefrontSlug: string; customerId: string }>;
}) {
    const { storefrontSlug, customerId } = await params;
    if (!/^\d+$/.test(customerId)) notFound();
    const id = Number(customerId);
    const [, thread, emails] = await Promise.all([
        requireStorefrontOwner(storefrontSlug),
        getSellerThread(storefrontSlug, id),
        getSavedEmails(storefrontSlug),
    ]);
    const unread = thread.messages.some((m) => m.direction === "to_seller" && m.read_at === null);

    return (
        <EmailsFrame storefrontSlug={storefrontSlug} active="inbox">
            {unread && <MarkRead storefrontSlug={storefrontSlug} customerId={id} />}
            <div className="flex items-baseline justify-between gap-3">
                <h2 className="truncate font-medium text-stone-900">{thread.customer.email}</h2>
                <Link href={`/${storefrontSlug}/emails/inbox`} className="text-sm text-stone-600 hover:text-stone-950">
                    All messages
                </Link>
            </div>
            <MessageThread messages={thread.messages} viewer="seller" otherName={thread.customer.email} />
            <MessageComposer
                replyTo={thread.messages.at(-1)?.subject ?? null}
                send={messageBuyer.bind(null, storefrontSlug, id)}
                saved={{ storefrontSlug, emails }}
            />
        </EmailsFrame>
    );
}
