import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, ArrowRight, Clock3, FileStack, ShieldCheck, Sparkles } from "lucide-react";
import { ArticleCard } from "@/components/ArticleCard";
import ArticleInteractiveTool from "@/components/ArticleInteractiveTool";
import { JsonLd } from "@/components/JsonLd";
import { MarkdownContent } from "@/components/MarkdownContent";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { getArticleToolSummary } from "@/lib/article-tools";
import {
  formatArticleDate,
  getAllArticleSummaries,
  getArticleBySlug,
  getRelatedArticleSummaries,
} from "@/lib/articles";
import { buildPageMetadata } from "@/lib/seo";
import {
  buildArticleJsonLd,
  buildBreadcrumbJsonLd,
  buildFaqJsonLd,
} from "@/lib/structured-data";
import { ButtonLink, StatusChip, Surface } from "@otdzen/ui";

export async function generateStaticParams() {
  const articles = await getAllArticleSummaries();
  return articles.map((article) => ({ slug: article.slug }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const article = await getArticleBySlug(slug);

  if (!article) {
    return {
      title: "Article not found | OTDZEN",
    };
  }

  const baseMetadata = buildPageMetadata({
    description: article.metaDescription,
    path: `/articles/${article.slug}`,
    title: article.metaTitle,
    type: "article",
  });

  return {
    ...baseMetadata,
    authors: [{ name: article.authorName }],
    keywords: article.tags,
    openGraph: {
      ...baseMetadata.openGraph,
      authors: [article.authorName],
      modifiedTime: article.dateModified,
      publishedTime: article.datePublished,
      tags: article.tags,
      type: "article",
    },
  };
}

export default async function ArticleDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const article = await getArticleBySlug(slug);

  if (!article) {
    notFound();
  }

  const relatedArticles = await getRelatedArticleSummaries(article);
  const tool = getArticleToolSummary(article.slug);
  const faqJsonLd = buildFaqJsonLd(article.faqItems);

  return (
    <div className="pb-16">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: "Home", path: "/" },
            { name: "Articles", path: "/articles" },
            { name: article.title, path: `/articles/${article.slug}` },
          ]),
          buildArticleJsonLd(article),
          faqJsonLd,
        ]}
      />
      <MarketingHeader activeSection="articles" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-10 pt-12 sm:px-6 lg:px-8 lg:pb-14 lg:pt-18">
          <div className="space-y-6">
            <Link
              href="/articles"
              className="inline-flex items-center gap-2 text-sm font-semibold text-[var(--brand-slate)] transition hover:text-[var(--brand-navy)]"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to articles
            </Link>

            <div className="space-y-5">
              <div className="flex flex-wrap items-center gap-3">
                <StatusChip tone="info">{article.category}</StatusChip>
                <span className="inline-flex items-center gap-2 text-sm font-medium text-[var(--brand-slate)]">
                  <Clock3 className="h-4 w-4 text-[var(--brand-teal)]" />
                  {article.readingTimeMinutes} min read
                </span>
                <span className="inline-flex items-center gap-2 text-sm font-medium text-[var(--brand-slate)]">
                  <FileStack className="h-4 w-4 text-[var(--brand-teal)]" />
                  {article.wordCount.toLocaleString()} words
                </span>
                <span className="text-sm font-medium text-[var(--brand-slate)]">
                  Published {formatArticleDate(article.datePublished)}
                </span>
                <span className="text-sm font-medium text-[var(--brand-slate)]">
                  Updated {formatArticleDate(article.dateModified)}
                </span>
              </div>

              <div className="space-y-4">
                <h1 className="max-w-4xl text-4xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-5xl lg:text-6xl">
                  {article.title}
                </h1>
                <Surface tone="accent" padding="md" className="max-w-3xl">
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                    Quick answer
                  </p>
                  <p className="mt-3 text-base leading-8 text-[var(--brand-slate)] sm:text-lg">
                    {article.quickAnswer}
                  </p>
                </Surface>
                <p className="max-w-3xl text-lg leading-8 text-[var(--brand-slate)] sm:text-xl">
                  {article.metaDescription}
                </p>
                <p className="text-sm leading-7 text-[var(--brand-slate)]">
                  By {article.authorName}
                  {article.reviewedBy ? ` - Reviewed by ${article.reviewedBy}` : ""}
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                {article.tags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded-full bg-[var(--surface-muted)] px-3 py-1 text-xs font-medium text-[var(--brand-slate)]"
                  >
                    {tag}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 pb-8 sm:px-6 lg:px-8">
          <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem] xl:grid-cols-[minmax(0,1fr)_22rem] xl:gap-10">
            <Surface tone="default" padding="lg" className="overflow-hidden lg:order-1">
              <div className="space-y-8">
                {tool ? <ArticleInteractiveTool slug={article.slug} /> : null}

                <MarkdownContent className="space-y-7" content={article.body} />

                {article.ctaLabel ? (
                  <Surface tone="accent" padding="lg" className="border border-[rgba(18,181,203,0.2)]">
                    <div className="space-y-4">
                      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                        OTDZEN resource
                      </p>
                      <h2 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)]">
                        {article.ctaLabel}
                      </h2>
                      <p className="max-w-2xl text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
                        {tool
                          ? "Use the companion tool above to work through the decision in real numbers, then move the real quote or deal into OTDZEN when it is worth chasing."
                          : "Use OTDZEN to bring the same buyer-side discipline into a real quote review: compare offers on the clean out-the-door number, spot added fees, and send your own counters."}
                      </p>
                      <div className="flex flex-wrap items-center gap-3">
                        <ButtonLink href={tool ? "#article-tool" : "/audit"}>
                          {tool ? tool.cta : "Audit a quote"}
                        </ButtonLink>
                        <ButtonLink href="/articles" tone="secondary">
                          Browse more articles
                        </ButtonLink>
                      </div>
                    </div>
                  </Surface>
                ) : null}
              </div>
            </Surface>

            <div className="space-y-5 lg:order-2 lg:sticky lg:top-24 lg:self-start">
              {article.headings.length > 0 ? (
                <Surface tone="muted" padding="md">
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                    On this page
                  </p>
                  <nav className="mt-4 space-y-2">
                    {article.headings.map((heading) => (
                      <a
                        key={heading.id}
                        href={`#${heading.id}`}
                        className={`block rounded-2xl px-3 py-2 text-sm leading-6 transition hover:bg-white hover:text-[var(--brand-navy)] ${
                          heading.level === 3
                            ? "ml-3 text-[var(--brand-slate)]"
                            : "font-medium text-[var(--brand-navy)]"
                        }`}
                      >
                        {heading.text}
                      </a>
                    ))}
                  </nav>
                </Surface>
              ) : null}

              {tool ? (
                <Surface tone="accent" padding="md">
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                    Interactive companion
                  </p>
                  <div className="mt-4 flex items-start gap-3">
                    <Sparkles className="mt-0.5 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
                    <div>
                      <p className="text-sm font-semibold text-[var(--brand-navy)]">{tool.title}</p>
                      <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                        {tool.teaser}
                      </p>
                      <a
                        href="#article-tool"
                        className="mt-4 inline-flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:text-[var(--brand-teal)]"
                      >
                        {tool.cta}
                        <ArrowRight className="h-4 w-4" />
                      </a>
                    </div>
                  </div>
                </Surface>
              ) : null}

              <Surface tone="default" padding="md">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                  Why this matters
                </p>
                <div className="mt-4 flex items-start gap-3">
                  <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
                  <p className="text-sm leading-7 text-[var(--brand-slate)]">
                    Better buying outcomes usually come from cleaner process, not louder pressure.
                    Get the total clear, slow down around fees and financing, and keep the approval
                    moments explicit.
                  </p>
                </div>
              </Surface>

              <Surface tone="default" padding="md">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                  Continue with OTDZEN
                </p>
                <div className="mt-4 space-y-4">
                  <p className="text-sm leading-7 text-[var(--brand-slate)]">
                    Ready to apply this to a real quote? Bring your offer into OTDZEN and compare the
                    clean out-the-door picture before you commit.
                  </p>
                  <ButtonLink href="/audit" fullWidth>
                    Audit my quote
                  </ButtonLink>
                </div>
              </Surface>
            </div>
          </div>
        </section>

        {relatedArticles.length > 0 ? (
          <section className="mx-auto max-w-[80rem] px-4 py-8 sm:px-6 lg:px-8 lg:py-12">
            <div className="mb-8 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  Related reading
                </p>
                <h2 className="mt-2 text-3xl font-semibold tracking-tight text-[var(--brand-navy)]">
                  Keep going while the process is still calm.
                </h2>
              </div>
              <Link
                href="/articles"
                className="inline-flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:text-[var(--brand-teal)]"
              >
                See the full library
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
            <div className="grid gap-5 lg:grid-cols-3">
              {relatedArticles.map((relatedArticle) => (
                <ArticleCard key={relatedArticle.slug} article={relatedArticle} />
              ))}
            </div>
          </section>
        ) : null}
      </main>

      <MarketingFooter />
    </div>
  );
}
