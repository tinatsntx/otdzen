import type { Metadata } from "next";
import { cookies } from "next/headers";
import BuyerSignOutButton from "@/components/BuyerSignOutButton";
import SignOutButton from "@/components/SignOutButton";
import WorkspaceSidebar from "@/components/WorkspaceSidebar";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";
import { noIndexRobots } from "@/lib/seo";
import { fetchApiJson } from "@/lib/server-api";
import type { DashboardStats } from "@/lib/types";
import { ButtonLink, PageShell, TopStatusBar } from "@otdzen/ui";

export const metadata: Metadata = {
  robots: noIndexRobots,
};

async function getStats() {
  try {
    return await fetchApiJson<DashboardStats>("/api/dashboard/stats");
  } catch (error) {
    console.error("Failed to fetch dashboard stats for shell:", error);
    return null;
  }
}

export default async function BuyerLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const cookieStore = await cookies();
  const operatorSession = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);
  const buyerSession = await getBuyerSession(cookieStore.get(BUYER_SESSION_COOKIE)?.value);
  const stats = await getStats();

  if (operatorSession) {
    return (
      <PageShell
        sidebar={
          <WorkspaceSidebar
            mode="operator"
            operatorRole={operatorSession.role}
            sessionLabel={`${operatorSession.name} • ${operatorSession.email}`}
          />
        }
        topBar={
          <TopStatusBar
            title="Operations workspace"
            subtitle="Monitor request coverage, quote intake, and approvals from one quiet internal shell."
            status={[
              { label: operatorSession.role, tone: "info" },
              {
                label:
                  stats && stats.pending_approvals > 0
                    ? `${stats.pending_approvals} approvals pending`
                    : "No approvals pending",
                tone: stats && stats.pending_approvals > 0 ? "warning" : "success",
              },
              {
                label:
                  stats && stats.quotes_received > 0
                    ? `${stats.quotes_received} quotes rescued`
                    : "Awaiting inbound quotes",
                tone: "neutral",
              },
            ]}
            actions={<SignOutButton />}
          />
        }
      >
        {children}
      </PageShell>
    );
  }

  return (
    <PageShell
      sidebar={
        <WorkspaceSidebar
          mode="buyer"
          sessionLabel={buyerSession ? `${buyerSession.legalName} • ${buyerSession.email}` : null}
        />
      }
      topBar={
        <TopStatusBar
          title="Buyer workspace"
          subtitle="Compare clean OTD offers, review structured dealer conversations, and approve only the moments that need you."
          status={[
            { label: "Protected contact info", tone: "info" },
            {
              label:
                stats && stats.pending_approvals > 0
                  ? `${stats.pending_approvals} approvals pending`
                  : "No approvals pending",
              tone: stats && stats.pending_approvals > 0 ? "warning" : "success",
            },
            {
              label:
                stats && stats.active_requests > 0
                  ? `${stats.active_requests} active requests`
                  : "Start your first request",
              tone: "neutral",
            },
          ]}
          actions={
            buyerSession ? (
              <BuyerSignOutButton />
            ) : (
              <ButtonLink href="/auth?next=/app" tone="secondary" size="sm">
                Sign in
              </ButtonLink>
            )
          }
        />
      }
    >
      {children}
    </PageShell>
  );
}
