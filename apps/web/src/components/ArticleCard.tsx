import Link from "next/link";
import { ArrowRight, Clock3, Sparkles } from "lucide-react";
import { getArticleToolSummary } from "@/lib/article-tools";
import { formatArticleDate, type ArticleSummary } from "@/lib/articles";
import { cn } from "@/lib/utils";
import { Surface } from "@otdzen/ui";

export function ArticleCard({
  article,
  className,
  featured = false,
}: {
  article: ArticleSummary;
  className?: string;
  featured?: boolean;
}) {
  const tool = getArticleToolSummary(article.slug);

  return (
    <Link
      href={`/articles/${article.slug}`}
      className={cn("group block h-full", className)}
    >
      <Surface
        tone={featured ? "accent" : "default"}
        padding="lg"
        className="flex h-full flex-col justify-between transition duration-200 group-hover:-translate-y-1 group-hover:shadow-[0_28px_70px_rgba(15,23,42,0.11)]"
      >
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-3 text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
            <span className="rounded-full border border-[var(--border-soft)] bg-white/80 px-3 py-1 text-[var(--brand-navy)]">
              {article.category}
            </span>
            {tool ? (
              <span className="inline-flex items-center gap-2 rounded-full border border-[rgba(18,181,203,0.18)] bg-[rgba(18,181,203,0.08)] px-3 py-1 text-[var(--brand-teal)]">
                <Sparkles className="h-3.5 w-3.5" />
                {tool.badge}
              </span>
            ) : null}
            <span className="inline-flex items-center gap-2">
              <Clock3 className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
              {article.readingTimeMinutes} min read
            </span>
            <span>Updated {formatArticleDate(article.dateModified)}</span>
          </div>

          <div className="space-y-3">
            <h3 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)]">
              {article.title}
            </h3>
            <p className="text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
              {article.excerpt}
            </p>
          </div>
        </div>

        <div className="mt-8 space-y-4">
          <div className="flex flex-wrap gap-2">
            {article.tags.slice(0, 3).map((tag) => (
              <span
                key={tag}
                className="rounded-full bg-[var(--surface-muted)] px-3 py-1 text-xs font-medium text-[var(--brand-slate)]"
              >
                {tag}
              </span>
            ))}
          </div>

          <div className="inline-flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)] transition group-hover:text-[var(--brand-teal)]">
            {tool ? "Open article + tool" : "Read article"}
            <ArrowRight className="h-4 w-4" />
          </div>
        </div>
      </Surface>
    </Link>
  );
}
