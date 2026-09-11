import type { ReactNode } from "react";
import { Suspense } from "react";
import AccountPrivacyPanel from "@/components/AccountPrivacyPanel";
import LocalTimestamp from "@/components/LocalTimestamp";
import { PackageCheckoutButton } from "@/components/PackageCheckoutButton";
import { PackageCheckoutResume } from "@/components/PackageCheckoutResume";
import { PurchaseCheckoutStatus } from "@/components/PurchaseCheckoutStatus";
import { launchPricing, publicLaunchPricingPackages, type LaunchPricingPackage } from "@/lib/launch-pricing";
import { ApiRequestError, fetchApiJsonStrict } from "@/lib/server-api";
import type { BuyerProfile } from "@/lib/types";
import { ButtonLink, MetricStrip, SectionHeader, StatusChip, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getBuyerProfile() {
  try {
    return await fetchApiJsonStrict<BuyerProfile>("/api/auth/me");
  } catch (error) {
    if (error instanceof ApiRequestError && (error.status === 401 || error.status === 403)) {
      return null;
    }
    throw error;
  }
}

export default async function AccountPage() {
  const profile = await getBuyerProfile();

  if (!profile) {
    return (
      <div className="space-y-6">
        <Surface tone="default" padding="lg">
          <SectionHeader
            eyebrow="Buyer account"
            title="Sign in to view your account."
            description="Your plan, request limits, and available package paths are tied to your buyer profile."
            actions={
              <ButtonLink href="/auth?next=/app/account" size="sm">
                Sign in
              </ButtonLink>
            }
          />
        </Surface>
      </div>
    );
  }

  const planLimitLabel = formatPlanLimits(profile);

  return (
    <div className="space-y-6">
      <Suspense fallback={null}>
        <PurchaseCheckoutStatus />
      </Suspense>
      <PackageCheckoutResume packages={publicLaunchPricingPackages} />
      <Surface tone="default" padding="lg">
        <SectionHeader
          eyebrow="Buyer account"
          title={profile.legal_name}
          description="Review the buyer profile, operational access tier, and one-time package paths available for the next stage of the deal."
          actions={
            <ButtonLink href="/app/requests/new" size="sm">
              Start request
            </ButtonLink>
          }
        />
        <div className="mt-6 flex flex-wrap gap-2">
          <StatusChip tone="success">{formatStatus(profile.account_status)}</StatusChip>
          <StatusChip tone="info">{profile.plan_label ?? "Current access"}</StatusChip>
          <StatusChip tone="neutral">{launchPricing.headline}</StatusChip>
        </div>
      </Surface>

      <MetricStrip
        items={[
          {
            label: "Current plan",
            value: profile.plan_label ?? "Current access",
            detail: "Operational access tier on your buyer record.",
            emphasis: "accent",
          },
          {
            label: "Active requests",
            value: String(profile.active_request_count ?? 0),
            detail: profile.latest_request_at ? "Latest request activity is saved on your account." : "No saved request has been opened yet.",
          },
          {
            label: "Request limit",
            value: profile.plan_limits?.max_active_requests ?? "N/A",
            detail: planLimitLabel,
          },
          {
            label: "Dealer outreach",
            value: profile.plan_limits?.max_dealer_outreach ?? "N/A",
            detail: "Maximum dealer outreach slots for the current access tier.",
          },
        ]}
      />

      <div className="grid gap-6 xl:grid-cols-[0.85fr_1.15fr]">
        <Surface tone="muted" padding="lg">
          <SectionHeader
            eyebrow="Profile"
            title="Account details"
            description="Use this to confirm the buyer record OTDZEN uses for saved requests, approvals, and policy-safe context."
          />
          <dl className="mt-8 grid gap-4 text-sm">
            <AccountField label="Email" value={profile.email} />
            <AccountField label="Home state" value={profile.home_state ?? "Not set"} />
            <AccountField label="Phone" value={profile.phone || "Not provided"} />
            <AccountField
              label="Joined"
              value={<LocalTimestamp value={profile.created_at ?? null} fallback="Unknown time" />}
            />
            <AccountField
              label="Last sign-in"
              value={<LocalTimestamp value={profile.last_login_at ?? null} fallback="Not recorded" />}
            />
          </dl>
          <AccountPrivacyPanel />
        </Surface>

        <Surface tone="default" padding="lg">
          <SectionHeader
            eyebrow="Upgrade paths"
            title="One-time package options"
            description={`${launchPricing.subheadline} ${launchPricing.assurances.join(" ")}`}
          />
          <div className="mt-8 grid gap-4 lg:grid-cols-2">
            {publicLaunchPricingPackages.map((pricingPackage) => (
              <PackageCard key={pricingPackage.id} pricingPackage={pricingPackage} />
            ))}
          </div>
          <div className="mt-6 rounded-[1.25rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-4 py-4 text-sm leading-7 text-[var(--brand-slate)]">
            {launchPricing.future_checkout_contract.approval_invariant}
          </div>
        </Surface>
      </div>
    </div>
  );
}

function PackageCard({ pricingPackage }: { pricingPackage: LaunchPricingPackage }) {
  return (
    <article
      className={`flex h-full min-w-0 flex-col rounded-[1.15rem] border px-5 py-5 ${
        pricingPackage.is_primary
          ? "border-[rgba(18,181,203,0.28)] bg-[var(--surface-ice-soft)]"
          : "border-[var(--border-soft)] bg-white"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
            {pricingPackage.billing_label}
          </p>
          <h2 className="mt-2 text-xl font-semibold text-[var(--brand-navy)]">{pricingPackage.name}</h2>
        </div>
        <p className="shrink-0 text-xl font-semibold text-[var(--brand-navy)]">{pricingPackage.price_label}</p>
      </div>
      <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{pricingPackage.short_description}</p>
      <ul className="mt-5 space-y-2 text-sm leading-6 text-[var(--brand-slate)]">
        {pricingPackage.included.slice(0, 5).map((item) => (
          <li key={item} className="flex gap-2">
            <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--brand-teal)]" />
            <span>{item}</span>
          </li>
        ))}
      </ul>
      <div className="mt-auto pt-6">
        <PackageCheckoutButton pricingPackage={pricingPackage} size="sm" fullWidth />
      </div>
    </article>
  );
}

function AccountField({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-[1rem] border border-[var(--border-soft)] bg-white px-4 py-4">
      <dt className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">{label}</dt>
      <dd className="mt-2 break-words text-base font-medium text-[var(--brand-navy)]">{value}</dd>
    </div>
  );
}

function formatPlanLimits(profile: BuyerProfile) {
  if (!profile.plan_limits) {
    return "Plan limits are not available for this account.";
  }
  return `Up to ${profile.plan_limits.max_active_requests} active request${
    profile.plan_limits.max_active_requests === 1 ? "" : "s"
  } and ${profile.plan_limits.max_dealer_outreach} dealer outreach slot${
    profile.plan_limits.max_dealer_outreach === 1 ? "" : "s"
  }.`;
}

function formatStatus(value: string | null | undefined) {
  if (!value) {
    return "Unknown";
  }
  return value
    .split(/[_\s-]+/)
    .filter(Boolean)
    .map((part) => `${part.charAt(0).toUpperCase()}${part.slice(1)}`)
    .join(" ");
}
