import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";

export const dynamic = "force-dynamic";

export default async function IntakeAliasPage() {
  const cookieStore = await cookies();
  const buyerSession = await getBuyerSession(cookieStore.get(BUYER_SESSION_COOKIE)?.value);
  if (!buyerSession) {
    redirect("/auth?mode=create&next=/intake");
  }
  redirect("/app/requests/new");
}
