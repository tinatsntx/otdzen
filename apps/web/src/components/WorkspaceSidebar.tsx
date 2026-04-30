"use client";

import {
  CheckCircle2,
  ClipboardList,
  LayoutDashboard,
  PhoneCall,
  PlusCircle,
  Scale,
  ShieldAlert,
  Store,
  Users,
} from "lucide-react";
import { usePathname } from "next/navigation";
import BrandMark from "@/components/BrandMark";
import { AppSidebar, StatusChip, type AppSidebarItem } from "@otdzen/ui";

type WorkspaceSidebarProps = {
  mode: "buyer" | "operator";
  operatorRole?: string;
  sessionLabel?: string | null;
};

export default function WorkspaceSidebar({
  mode,
  operatorRole,
  sessionLabel,
}: WorkspaceSidebarProps) {
  const pathname = usePathname();

  const items: AppSidebarItem[] =
    mode === "operator"
      ? [
          { href: "/app", label: "Home", icon: <LayoutDashboard className="h-4 w-4" />, section: "Workspace" },
          { href: "/app#live-requests", label: "Live requests", icon: <ClipboardList className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/dealers", label: "Dealers", icon: <Store className="h-4 w-4" />, section: "Operations" },
          { href: "/app/voice", label: "Voice calls", icon: <PhoneCall className="h-4 w-4" />, section: "Operations" },
          { href: "/app/compare", label: "Compare offers", icon: <Scale className="h-4 w-4" />, section: "Operations" },
          { href: "/app#approval-queue", label: "Approval queue", icon: <CheckCircle2 className="h-4 w-4" />, section: "Controls" },
          { href: "/app/activity", label: "Activity", icon: <ShieldAlert className="h-4 w-4" />, section: "Controls" },
          ...(operatorRole === "admin"
            ? [{ href: "/app/operators", label: "Operators", icon: <Users className="h-4 w-4" />, section: "Controls" }]
            : []),
        ]
      : [
          { href: "/app", label: "Home", icon: <LayoutDashboard className="h-4 w-4" />, section: "Workspace" },
          { href: "/app#active-requests", label: "Active requests", icon: <ClipboardList className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/requests/new", label: "New request", icon: <PlusCircle className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/compare", label: "Compare offers", icon: <Scale className="h-4 w-4" />, section: "Tools" },
          { href: "/app#approval-center", label: "Approvals", icon: <CheckCircle2 className="h-4 w-4" />, section: "Tools" },
          { href: "/app/activity", label: "Activity", icon: <ShieldAlert className="h-4 w-4" />, section: "Tools" },
        ];

  const itemsWithState = items.map((item) => ({
    ...item,
    active: isActiveItem(pathname, item.href),
  }));

  return (
    <AppSidebar
      brand={
        <>
          <BrandMark className="h-11 w-11" />
          <div>
            <p className="text-lg font-semibold tracking-tight text-[var(--brand-navy)]">
              OTD<span className="text-[var(--brand-teal)]">ZEN</span>
            </p>
            <p className="text-xs uppercase tracking-[0.16em] text-[var(--brand-slate)]">
              OTDZEN, LLC
            </p>
          </div>
        </>
      }
      caption={
        mode === "operator"
          ? "Operations workspace for coverage, dealers, voice, and approvals."
          : "Buyer workspace for requests, offers, and approvals."
      }
      items={itemsWithState}
      footer={
        <div className="space-y-3">
          <StatusChip tone={mode === "operator" ? "info" : "success"}>
            {mode === "operator" ? "Internal workspace" : "Buyer-authenticated"}
          </StatusChip>
          {sessionLabel ? (
            <p className="text-sm leading-6 text-[var(--brand-slate)]">{sessionLabel}</p>
          ) : null}
        </div>
      }
    />
  );
}

function isActiveItem(pathname: string, href: string) {
  if (href === "/app") {
    return pathname === "/app";
  }
  if (href === "/app#active-requests") {
    return pathname.startsWith("/app/requests") && pathname !== "/app/requests/new";
  }
  if (href === "/app/requests/new") {
    return pathname === "/app/requests/new";
  }
  if (href.includes("#")) {
    return false;
  }
  return pathname === href || pathname.startsWith(`${href}/`);
}
