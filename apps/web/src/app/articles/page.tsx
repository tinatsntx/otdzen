import type { Metadata } from "next";
import Link from "next/link";
import { ArrowRight, BookOpenText, Calculator, Clock3, Library, ShieldCheck } from "lucide-react";
import { ArticleCard } from "@/components/ArticleCard";
import { JsonLd } from "@/components/JsonLd";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { getArticleToolCount } from "@/lib/article-tools";
import { getAllArticleSummaries } from "@/lib/articles";
import { buildPageMetadata } from "@/lib/seo";
import { buildArticlesCollectionJsonLd, buildBreadcrumbJsonLd } from "@/lib/structured-data";
import { ButtonLink, SectionHeader, StatusChip, Surface } from "@otdzen/ui";

export const metadata: Metadata = buildPageMetadata({
  description:
    "Browse OTDZEN buyer guides on out-the-door pricing, finance-office red flags, first-time buying, used-car inspections, and choosing between new and used.",
  path: "/articles",
  title: "Car Buying Articles: OTD Price, Dealer Fees, and Buyer Guides | OTDZEN",
});

export default async function ArticlesIndexPage() {
  const articles = await getAllArticleSummaries();
  const featuredArticle = articles[0] ?? null;
  const remainingArticles = featuredArticle ? articles.slice(1) : [];
  const categoryCount = new Set(articles.map((article) => article.category)).size;
  const toolCount = getArticleToolCount(articles.map((article) => article.slug));
  const totalReadingMinutes = articles.reduce(
    (total, article) => total + article.readingTimeMinutes,
    0,
  );

  return (
    <div className="pb-16">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: "Home", path: "/" },
            { name: "Articles", path: "/articles" },
          ]),
          buildArticlesCollectionJsonLd(articles),
        ]}
      />
      <MarketingHeader activeSection="articles" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-12 pt-12 sm:px-6 lg:px-8 lg:pb-18 lg:pt-20">
          <div className="grid gap-8 lg:grid-cols-[minmax(0,1.05fr)_minmax(18rem,0.95fr)] lg:items-start">
            <div className="space-y-6">
              <StatusChip tone="info">Buyer-side education for cleaner OTD decisions</StatusChip>
              <div className="space-y-4">
                <p className="text-sm font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
                  Articles
                </p>
                <h1 className="max-w-4xl text-4xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-5xl lg:text-6xl">
                  Practical car-buying guides grounded in clean totals, calm process, and fewer surprises.
                </h1>
                <p className="max-w-3xl text-lg leading-8 text-[var(--brand-slate)] sm:text-xl">
                  These articles are written the same way OTDZEN is built: start with the number
                  that matters, surface hidden friction early, and pair the guide with a working
                  calculator, checklist, or planning tool.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <ButtonLink href="/audit" size="lg">
                  Upload a quote
                </ButtonLink>
                <ButtonLink href="/#product" tone="secondary" size="lg">
                  See the product
                </ButtonLink>
              </div>
            </div>

            <Surface tone="accent" padding="lg" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1">
              <StatCard icon={<Library className="h-5 w-5" />} label="Published guides" value={String(articles.length)} />
              <StatCard icon={<BookOpenText className="h-5 w-5" />} label="Core categories" value={String(categoryCount)} />
              <StatCard icon={<Calculator className="h-5 w-5" />} label="Interactive tools" value={String(toolCount)} />
              <StatCard icon={<Clock3 className="h-5 w-5" />} label="Combined reading time" value={`${totalReadingMinutes} min`} />
            </Surface>
          </div>
        </section>

        {featuredArticle ? (
          <section className="mx-auto max-w-[80rem] px-4 py-8 sm:px-6 lg:px-8 lg:py-12">
            <SectionHeader
              eyebrow="Featured"
              title="Start here if you want the biggest practical wins first."
              description="Begin with the core negotiation and pricing habits that make the rest of the process easier."
            />
            <div className="mt-8 grid gap-5 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,0.8fr)]">
              <ArticleCard article={featuredArticle} featured />
              <Surface tone="muted" padding="lg" className="h-full">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                  Why OTDZEN publishes guides
                </p>
                <h2 className="mt-4 text-2xl font-semibold tracking-tight text-[var(--brand-navy)]">
                  Because a calmer buyer makes better dealership decisions.
                </h2>
                <div className="mt-5 space-y-4 text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
                  <p>
                    The article library is there to help before a quote ever lands in your inbox.
                  </p>
                  <p>
                    Learn how to request clean pricing, spot finance-office pressure, inspect used
                    cars with discipline, and decide whether new or used fits your real budget.
                  </p>
                  <p>
                    Each guide now includes a companion mini app so the article turns into a usable
                    decision aid instead of just another browser tab.
                  </p>
                  <p>
                    Then use OTDZEN to compare your real quotes on the clean out-the-door number and get counters you send yourself.
                  </p>
                </div>
                <div className="mt-6 rounded-[1.4rem] border border-[rgba(18,181,203,0.18)] bg-white px-5 py-5">
                  <div className="flex items-start gap-3">
                    <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
                    <p className="text-sm leading-7 text-[var(--brand-slate)]">
                      OTDZEN stays buyer-side: clean totals first, explicit approvals for money and
                      signatures, and no pressure to chase a monthly payment before you understand
                      the deal.
                    </p>
                  </div>
                </div>
              </Surface>
            </div>
          </section>
        ) : null}

        {remainingArticles.length > 0 ? (
          <section className="mx-auto max-w-[80rem] px-4 py-12 sm:px-6 lg:px-8 lg:py-16">
            <SectionHeader
              eyebrow="Library"
              title="Explore the full guide collection."
              description="Read by topic, compare related guides, and come back when you need a steadier next step."
            />
            <div className="mt-8 grid gap-5 md:grid-cols-2 xl:grid-cols-2">
              {remainingArticles.map((article) => (
                <ArticleCard key={article.slug} article={article} />
              ))}
            </div>
          </section>
        ) : null}

        <section className="mx-auto max-w-[80rem] px-4 pt-8 sm:px-6 lg:px-8 lg:pt-12">
          <Surface tone="default" padding="lg" className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Ready to use it on a real deal?
              </p>
              <h2 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)]">
                Bring your quote into OTDZEN and see the clean out-the-door picture.
              </h2>
              <p className="max-w-2xl text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
                Articles help you prepare. The product helps you compare quotes, spot added fees, and
                send your own counters, with approval boundaries kept explicit once the numbers start moving.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <ButtonLink href="/audit" size="lg">
                Audit my quote
              </ButtonLink>
              <Link
                href="/#how-it-works"
                className="inline-flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:text-[var(--brand-teal)]"
              >
                See how it works
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </Surface>
        </section>
      </main>

      <MarketingFooter />
    </div>
  );
}

function StatCard({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-[1.4rem] border border-[rgba(18,181,203,0.16)] bg-white/90 px-5 py-5 shadow-[0_18px_44px_rgba(15,23,42,0.05)]">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-[var(--surface-muted)] text-[var(--brand-teal)]">
          {icon}
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
            {label}
          </p>
          <p className="mt-1 text-xl font-semibold text-[var(--brand-navy)]">{value}</p>
        </div>
      </div>
    </div>
  );
}
