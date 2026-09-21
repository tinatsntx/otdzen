"use client";

import { usePathname } from "next/navigation";
import BuyerSignOutButton from "@/components/BuyerSignOutButton";
import SignOutButton from "@/components/SignOutButton";
import ReportProblem from "@/components/ReportProblem";
import type { DashboardStats } from "@/lib/types";
import { ButtonLink, TopStatusBar } from "@otdzen/ui";

type WorkspaceTopBarProps = {
  mode: "buyer" | "operator";
  operatorRole?: string;
  buyerSessionPresent?: boolean;
  reportingEnabled?: boolean;
  stats: DashboardStats | null;
};

export default function WorkspaceTopBar({
  mode,
  operatorRole,
  buyerSessionPresent = false,
  reportingEnabled = false,
  stats,
}: WorkspaceTopBarProps) {
  const pathname = usePathname();
  const copy = resolveTopBarCopy(pathname, mode);

  return (
    <TopStatusBar
      title={copy.title}
      subtitle={copy.subtitle}
      status={mode === "operator" ? operatorStatus(operatorRole, stats) : buyerStatus(stats)}
      actions={
        mode === "operator" ? (
          <SignOutButton />
        ) : buyerSessionPresent ? (
          <>
            {reportingEnabled && <ReportProblem />}
            <ButtonLink href="/app/account" tone="secondary" size="sm">
              Account
            </ButtonLink>
            <BuyerSignOutButton />
          </>
        ) : (
          <ButtonLink href={`/auth?next=${encodeURIComponent(pathname || "/app")}`} tone="secondary" size="sm">
            Sign in
          </ButtonLink>
        )
      }
    />
  );
}

function resolveTopBarCopy(pathname: string, mode: "buyer" | "operator") {
  if (/^\/app\/requests\/[^/]+$/.test(pathname) && pathname !== "/app/requests/new") {
    return {
      title: "Request workspace",
      subtitle: "Coverage, quotes, dealer threads, files, and activity for this request.",
    };
  }

  if (pathname === "/app/requests") {
    return {
      title: mode === "operator" ? "Live requests" : "Active requests",
      subtitle: "Open a request to review coverage, quotes, approvals, and the next move.",
    };
  }

  if (pathname === "/app/requests/new") {
    return {
      title: "New request",
      subtitle: "Start a buyer-controlled vehicle search with clean OTD targets and approval gates.",
    };
  }

  if (pathname.startsWith("/app/compare")) {
    return {
      title: "Compare offers",
      subtitle: "Rank dealer quotes by clean OTD so unrelated fees do not hide the real winner.",
    };
  }

  if (pathname.startsWith("/app/activity")) {
    return {
      title: "Activity",
      subtitle: "Review buyer, system, sourcing, quote, and approval events in one audit trail.",
    };
  }

  if (pathname.startsWith("/app/account")) {
    return {
      title: "Account",
      subtitle: "Review your buyer profile, current access, and available package paths.",
    };
  }

  if (pathname.startsWith("/app/dealers")) {
    return {
      title: "Dealers",
      subtitle: "Manage dealer coverage, contact routes, and outreach readiness.",
    };
  }

  if (pathname.startsWith("/app/admin/automation")) {
    return {
      title: "Automation",
      subtitle: "Inspect channel health and use safe, policy-bound recovery controls.",
    };
  }

  if (pathname.startsWith("/app/admin/autopilot")) {
    return {
      title: "Autopilot Queue",
      subtitle: "Review activation intent and prepare plan-only kickoff checklists without starting outreach.",
    };
  }

  if (pathname.startsWith("/app/admin/analytics")) {
    return {
      title: "Analytics",
      subtitle: "Monitor founding access interest, product funnel, and workflow health without exposing buyer evidence.",
    };
  }

  if (pathname.startsWith("/app/voice")) {
    return {
      title: "Voice calls",
      subtitle: "Review call attempts and phone coverage for dealer outreach.",
    };
  }

  if (pathname.startsWith("/app/operators")) {
    return {
      title: "Operators",
      subtitle: "Manage internal access for staff and admin workspaces.",
    };
  }

  return {
    title: "Today",
    subtitle:
      mode === "operator"
        ? "Monitor coverage, quote intake, and approval bottlenecks."
        : "Track active requests, clean OTD offers, and approvals.",
  };
}

function buyerStatus(stats: DashboardStats | null) {
  return [
    { label: "Protected contact info", tone: "info" as const },
    {
      label:
        stats && stats.pending_approvals > 0
          ? `${stats.pending_approvals} approvals pending`
          : "No approvals pending",
      tone: stats && stats.pending_approvals > 0 ? ("warning" as const) : ("success" as const),
    },
    {
      label:
        stats && stats.active_requests > 0
          ? `${stats.active_requests} active requests`
          : "Start your first request",
      tone: "neutral" as const,
    },
  ];
}

function operatorStatus(operatorRole: string | undefined, stats: DashboardStats | null) {
  return [
    { label: operatorRole ?? "operator", tone: "info" as const },
    {
      label:
        stats && stats.pending_approvals > 0
          ? `${stats.pending_approvals} approvals pending`
          : "No approvals pending",
      tone: stats && stats.pending_approvals > 0 ? ("warning" as const) : ("success" as const),
    },
    {
      label:
        stats && stats.quotes_received > 0
          ? `${stats.quotes_received} quotes rescued`
          : "Awaiting inbound quotes",
      tone: "neutral" as const,
    },
  ];
}
