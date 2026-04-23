"use client";

import { LayoutDashboard, PhoneCall, PlusCircle, Scale, ShieldAlert, Store, Users } from "lucide-react";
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
          { href: "/app", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
          { href: "/app/dealers", label: "Dealers", icon: <Store className="h-4 w-4" /> },
          { href: "/app/voice", label: "Voice", icon: <PhoneCall className="h-4 w-4" /> },
          { href: "/app/compare", label: "Compare", icon: <Scale className="h-4 w-4" /> },
          { href: "/app/activity", label: "Audit", icon: <ShieldAlert className="h-4 w-4" /> },
          ...(operatorRole === "admin"
            ? [{ href: "/app/operators", label: "Operators", icon: <Users className="h-4 w-4" /> }]
            : []),
        ]
      : [
          { href: "/app", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
          { href: "/app/requests/new", label: "New request", icon: <PlusCircle className="h-4 w-4" /> },
          { href: "/app/compare", label: "Compare", icon: <Scale className="h-4 w-4" /> },
          { href: "/app/activity", label: "Audit", icon: <ShieldAlert className="h-4 w-4" /> },
        ];

  const itemsWithState = items.map((item) => ({
    ...item,
    active:
      pathname === item.href ||
      (item.href === "/app/requests/new" && pathname.startsWith("/app/requests")) ||
      (item.href !== "/app" && pathname.startsWith(`${item.href}/`)),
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
              {mode === "operator" ? "Operations workspace" : "Buyer workspace"}
            </p>
          </div>
        </>
      }
      caption={
        mode === "operator"
          ? "Review live request coverage, quote intake, and approvals without leaking internal language into the public product."
          : "Track clean OTD offers, protected dealer conversations, and approvals that still require your decision."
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
