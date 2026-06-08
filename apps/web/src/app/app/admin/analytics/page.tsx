import { redirect } from "next/navigation";
import { cookies } from "next/headers";
import { BarChart3 } from "lucide-react";
import OperatorLaunchInterestQueue from "@/components/OperatorLaunchInterestQueue";
import OperatorLaunchInterestSummary from "@/components/OperatorLaunchInterestSummary";
import OperatorProductAnalytics from "@/components/OperatorProductAnalytics";
import { OPERATOR_ACCESS_PATH, OPERATOR_SESSION_COOKIE, getOperatorSession } from "@/lib/operator-auth";
import { fetchApiJson } from "@/lib/server-api";
import type {
  AutopilotQuoteYieldSummaryRecord,
  LaunchInterestListRecord,
  LaunchInterestSummaryRecord,
  ProductEventSummaryRecord,
} from "@/lib/types";
import { SectionHeader, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

const DEFAULT_ANALYTICS_WINDOW_HOURS = 168;

async function getInitialSummary() {
  try {
    return await fetchApiJson<ProductEventSummaryRecord>(
      `/api/admin/product-events/summary?since_hours=${DEFAULT_ANALYTICS_WINDOW_HOURS}`,
    );
  } catch (error) {
    console.error("Failed to fetch product analytics summary:", error);
    return null;
  }
}

async function getInitialAutopilotQuoteYieldSummary() {
  try {
    return await fetchApiJson<AutopilotQuoteYieldSummaryRecord>(
      `/api/admin/autopilot/quote-yield-summary?since_hours=${DEFAULT_ANALYTICS_WINDOW_HOURS}`,
    );
  } catch (error) {
    console.error("Failed to fetch Autopilot quote-yield summary:", error);
    return null;
  }
}

async function getInitialLaunchInterestSummary() {
  try {
    return await fetchApiJson<LaunchInterestSummaryRecord>("/api/admin/launch-interest/summary");
  } catch (error) {
    console.error("Failed to fetch launch interest summary:", error);
    return null;
  }
}

async function getInitialLaunchInterestQueue() {
  try {
    return await fetchApiJson<LaunchInterestListRecord>("/api/admin/launch-interest?limit=50");
  } catch (error) {
    console.error("Failed to fetch launch interest queue:", error);
    return null;
  }
}

export default async function OperatorAnalyticsPage() {
  const cookieStore = await cookies();
  const operatorSession = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);

  if (!operatorSession) {
    redirect(`${OPERATOR_ACCESS_PATH}?next=/app/admin/analytics`);
  }

  const [
    initialSummary,
    initialAutopilotQuoteYieldSummary,
    initialLaunchInterestSummary,
    initialLaunchInterestQueue,
  ] = await Promise.all([
    getInitialSummary(),
    getInitialAutopilotQuoteYieldSummary(),
    getInitialLaunchInterestSummary(),
    getInitialLaunchInterestQueue(),
  ]);

  return (
    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Surface padding="lg">
        <SectionHeader
          eyebrow="Admin"
          title={
            <span className="flex items-center gap-3">
              <BarChart3 className="h-7 w-7 text-[var(--brand-teal)]" />
              Product analytics dashboard
            </span>
          }
          description="Monitor public quote audit activation, founding package interest, buyer workspace conversion, quote verification, Closing Shield review, and approval-gate decisions without exposing raw buyer evidence."
        />
      </Surface>

      <OperatorLaunchInterestSummary initialSummary={initialLaunchInterestSummary} />

      <OperatorLaunchInterestQueue initialQueue={initialLaunchInterestQueue} />

      <OperatorProductAnalytics
        initialSummary={initialSummary}
        initialAutopilotQuoteYieldSummary={initialAutopilotQuoteYieldSummary}
        initialWindowHours={DEFAULT_ANALYTICS_WINDOW_HOURS}
      />
    </div>
  );
}
