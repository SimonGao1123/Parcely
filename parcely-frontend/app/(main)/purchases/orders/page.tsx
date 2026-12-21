import MyPurchasesView from "@/app/(main)/_components/myPurchasesView";
import { pageParam } from "@/components/purchases/pager";

export default async function MyOrdersPage({
    searchParams,
}: {
    searchParams: Promise<{ page?: string | string[]; storefront?: string | string[] }>;
}) {
    const { page, storefront } = await searchParams;
    return (
        <MyPurchasesView
            kind="orders"
            page={pageParam(page)}
            storefront={typeof storefront === "string" && storefront ? storefront : null}
        />
    );
}
