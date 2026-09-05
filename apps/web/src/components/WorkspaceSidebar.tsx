"use client";

import {
  Activity,
  BarChart3,
  CheckCircle2,
  ClipboardList,
  FileStack,
  LayoutDashboard,
  MessagesSquare,
  PhoneCall,
  PlusCircle,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Store,
  UserCircle,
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
  const requestDetailBase = getRequestDetailBase(pathname);

  const items: AppSidebarItem[] =
    requestDetailBase
      ? buildRequestItems(requestDetailBase, mode, operatorRole)
      : mode === "operator"
      ? [
          { href: "/app", label: "Home", icon: <LayoutDashboard className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/requests", label: "Live requests", icon: <ClipboardList className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/dealers", label: "Dealers", icon: <Store className="h-4 w-4" />, section: "Operations" },
          { href: "/app/admin/analytics", label: "Analytics", icon: <BarChart3 className="h-4 w-4" />, section: "Operations" },
          { href: "/app/admin/autopilot", label: "Autopilot Queue", icon: <ShieldCheck className="h-4 w-4" />, section: "Operations" },
          { href: "/app/admin/pilot", label: "$99 Pilot", icon: <ShieldCheck className="h-4 w-4" />, section: "Operations" },
          { href: "/app/admin/automation", label: "Automation", icon: <Activity className="h-4 w-4" />, section: "Operations" },
          { href: "/app/voice", label: "Voice calls", icon: <PhoneCall className="h-4 w-4" />, section: "Operations" },
          { href: "/app/compare", label: "Compare offers", icon: <Scale className="h-4 w-4" />, section: "Operations" },
          { href: "/app/approvals", label: "Approval queue", icon: <CheckCircle2 className="h-4 w-4" />, section: "Controls" },
          { href: "/app/activity", label: "Activity", icon: <ShieldAlert className="h-4 w-4" />, section: "Controls" },
          ...(operatorRole === "admin"
            ? [{ href: "/app/operators", label: "Operators", icon: <Users className="h-4 w-4" />, section: "Controls" }]
            : []),
        ]
      : [
          { href: "/app", label: "Home", icon: <LayoutDashboard className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/requests", label: "Active requests", icon: <ClipboardList className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/requests/new", label: "New request", icon: <PlusCircle className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/account", label: "Account", icon: <UserCircle className="h-4 w-4" />, section: "Workspace" },
          { href: "/app/compare", label: "Compare offers", icon: <Scale className="h-4 w-4" />, section: "Tools" },
          { href: "/app/approvals", label: "Approvals", icon: <CheckCircle2 className="h-4 w-4" />, section: "Tools" },
          { href: "/app/activity", label: "Activity", icon: <ShieldAlert className="h-4 w-4" />, section: "Tools" },
        ];

  const itemsWithState = items.map((item) => ({
    ...item,
    active: isActiveItem(pathname, item.href),
  }));

  return (
    <AppSidebar
      brand={
        <BrandMark
          className="h-14 w-auto max-w-full"
          priority
          title="OTDZEN workspace"
          variant="horizontal"
        />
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
  if (href === "/app/requests/new") {
    return pathname === "/app/requests/new";
  }
  if (href === "/app/requests") {
    return pathname === "/app/requests";
  }
  if (href.includes("#")) {
    return false;
  }
  return pathname === href || pathname.startsWith(`${href}/`);
}

function getRequestDetailBase(pathname: string) {
  const match = pathname.match(/^\/app\/requests\/([^/]+)$/);
  if (!match || match[1] === "new") {
    return null;
  }
  return `/app/requests/${match[1]}`;
}

function buildRequestItems(base: string, mode: "buyer" | "operator", operatorRole?: string): AppSidebarItem[] {
  const sharedItems: AppSidebarItem[] = [
    { href: "/app/requests", label: mode === "operator" ? "All live requests" : "All active requests", icon: <ClipboardList className="h-4 w-4" />, section: "Request" },
    { href: base, label: "Overview", icon: <LayoutDashboard className="h-4 w-4" />, section: "Request" },
    { href: `${base}#buyer-spec`, label: "Buyer spec", icon: <Sparkles className="h-4 w-4" />, section: "Request" },
    { href: `${base}#dealer-coverage`, label: "Dealer coverage", icon: <Store className="h-4 w-4" />, section: "Request" },
    { href: `${base}#compare-board`, label: "Compare table", icon: <Scale className="h-4 w-4" />, section: "Request" },
    { href: `${base}#dealer-threads`, label: "Dealer threads", icon: <MessagesSquare className="h-4 w-4" />, section: "Request" },
    { href: `${base}#quote-files`, label: "Quote files", icon: <FileStack className="h-4 w-4" />, section: "Request" },
    { href: `${base}#request-activity`, label: "Activity", icon: <ShieldAlert className="h-4 w-4" />, section: "Request" },
    { href: "/app/requests/new", label: "New request", icon: <PlusCircle className="h-4 w-4" />, section: "Workspace" },
    { href: `/app/compare?request_id=${base.split("/").pop()}`, label: "Full compare board", icon: <Scale className="h-4 w-4" />, section: "Workspace" },
    { href: "/app/account", label: "Account", icon: <UserCircle className="h-4 w-4" />, section: "Workspace" },
  ];

  if (mode !== "operator") {
    return sharedItems;
  }

  return [
    ...sharedItems,
    { href: "/app/dealers", label: "Dealer registry", icon: <Store className="h-4 w-4" />, section: "Operations" },
    { href: "/app/admin/analytics", label: "Analytics", icon: <BarChart3 className="h-4 w-4" />, section: "Operations" },
    { href: "/app/admin/autopilot", label: "Autopilot Queue", icon: <ShieldCheck className="h-4 w-4" />, section: "Operations" },
    { href: "/app/admin/pilot", label: "$99 Pilot", icon: <ShieldCheck className="h-4 w-4" />, section: "Operations" },
    { href: "/app/admin/automation", label: "Automation", icon: <Activity className="h-4 w-4" />, section: "Operations" },
    { href: "/app/voice", label: "Voice calls", icon: <PhoneCall className="h-4 w-4" />, section: "Operations" },
    ...(operatorRole === "admin"
      ? [{ href: "/app/operators", label: "Operators", icon: <Users className="h-4 w-4" />, section: "Operations" }]
      : []),
  ];
}
