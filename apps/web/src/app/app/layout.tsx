import type { Metadata } from "next";
import { cookies } from "next/headers";
import WorkspaceSidebar from "@/components/WorkspaceSidebar";
import WorkspaceTopBar from "@/components/WorkspaceTopBar";
import ZenGuideDrawer from "@/components/ZenGuideDrawer";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";
import { noIndexRobots } from "@/lib/seo";
import { fetchApiJson } from "@/lib/server-api";
import type { DashboardStats } from "@/lib/types";
import { PageShell } from "@otdzen/ui";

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
        topBar={<WorkspaceTopBar mode="operator" operatorRole={operatorSession.role} stats={stats} />}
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
      topBar={<WorkspaceTopBar mode="buyer" buyerSessionPresent={Boolean(buyerSession)} stats={stats} />}
    >
      {children}
      <ZenGuideDrawer buyerSessionPresent={Boolean(buyerSession)} />
    </PageShell>
  );
}
