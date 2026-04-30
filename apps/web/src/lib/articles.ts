import { promises as fs } from "node:fs";
import path from "node:path";
import { cache } from "react";
import {
  createHeadingIdResolver,
  normalizeMarkdown,
  resolveMarkdownHref,
  stripMarkdownFormatting,
} from "@/lib/markdown-shared";

const ARTICLE_FILE_NAMES = [
  "how-to-ask-for-an-out-the-door-price-by-email.md",
  "finance-office-red-flags-rate-markups-and-add-ons.md",
  "used-car-inspection-checklist-before-you-buy.md",
  "first-time-car-buyer-playbook.md",
  "new-vs-used-car-how-to-decide-with-total-cost-in-mind.md",
] as const;

const ARTICLES_DIRECTORY = path.join(process.cwd(), "content", "articles");
const CTA_SECTION_PATTERN =
  /(?:^|\n)## CTA placeholder\n([\s\S]*?)(?=(?:\n## Related reading\n)|$)/;
const RELATED_READING_PATTERN = /(?:^|\n)## Related reading\n([\s\S]*)$/;

type ArticleFrontMatterKey =
  | "author_name"
  | "date_modified"
  | "date_published"
  | "title"
  | "meta_title"
  | "meta_description"
  | "quick_answer"
  | "reviewed_by"
  | "slug"
  | "tags"
  | "category"
  | "intent"
  | "status";

type ParsedFrontMatter = Record<ArticleFrontMatterKey, string | string[] | undefined>;

export type ArticleHeading = {
  id: string;
  level: 2 | 3;
  text: string;
};

export type ArticleRelatedReadingLink = {
  href: string;
  slug: string | null;
  title: string;
};

export type ArticleFaqItem = {
  answer: string;
  question: string;
};

export type ArticleMetadata = {
  authorName: string;
  category: string;
  dateModified: string;
  datePublished: string;
  intent: string | null;
  metaDescription: string;
  metaTitle: string;
  quickAnswer: string;
  reviewedBy: string | null;
  slug: string;
  sourceFileName: string;
  status: string | null;
  tags: string[];
  title: string;
};

export type ArticleSummary = ArticleMetadata & {
  excerpt: string;
  readingTimeMinutes: number;
  wordCount: number;
};

export type Article = ArticleSummary & {
  body: string;
  ctaLabel: string | null;
  faqItems: ArticleFaqItem[];
  headings: ArticleHeading[];
  relatedReading: ArticleRelatedReadingLink[];
};

function parseScalarValue(rawValue: string) {
  const trimmedValue = rawValue.trim();

  if (
    (trimmedValue.startsWith('"') && trimmedValue.endsWith('"')) ||
    (trimmedValue.startsWith("'") && trimmedValue.endsWith("'"))
  ) {
    const quote = trimmedValue[0];

    if (quote === '"') {
      try {
        return JSON.parse(trimmedValue);
      } catch {
        return trimmedValue.slice(1, -1);
      }
    }

    return trimmedValue.slice(1, -1);
  }

  return trimmedValue;
}

function parseFrontMatter(markdown: string) {
  const normalizedMarkdown = normalizeMarkdown(markdown);

  if (!normalizedMarkdown.startsWith("---\n")) {
    throw new Error("Article is missing front matter.");
  }

  const closingMarkerIndex = normalizedMarkdown.indexOf("\n---\n", 4);

  if (closingMarkerIndex === -1) {
    throw new Error("Article front matter is not terminated.");
  }

  const rawFrontMatter = normalizedMarkdown.slice(4, closingMarkerIndex);
  const body = normalizedMarkdown.slice(closingMarkerIndex + 5).trim();
  const parsedFrontMatter: ParsedFrontMatter = {
    author_name: undefined,
    category: undefined,
    date_modified: undefined,
    date_published: undefined,
    intent: undefined,
    meta_description: undefined,
    meta_title: undefined,
    quick_answer: undefined,
    reviewed_by: undefined,
    slug: undefined,
    status: undefined,
    tags: undefined,
    title: undefined,
  };

  let activeArrayKey: ArticleFrontMatterKey | null = null;

  for (const line of rawFrontMatter.split("\n")) {
    if (!line.trim()) {
      continue;
    }

    const fieldMatch = /^([a-z_]+):\s*(.*)$/.exec(line);

    if (fieldMatch) {
      const [, rawKey, rawValue] = fieldMatch;
      const key = rawKey as ArticleFrontMatterKey;

      activeArrayKey = null;

      if (rawValue === "") {
        parsedFrontMatter[key] = [];
        activeArrayKey = key;
        continue;
      }

      parsedFrontMatter[key] = parseScalarValue(rawValue);
      continue;
    }

    const listMatch = /^\s*-\s+(.*)$/.exec(line);

    if (listMatch && activeArrayKey) {
      const currentValue = parsedFrontMatter[activeArrayKey];

      if (!Array.isArray(currentValue)) {
        throw new Error(`Front matter field "${activeArrayKey}" is not a list.`);
      }

      currentValue.push(parseScalarValue(listMatch[1]));
      continue;
    }

    throw new Error(`Unsupported front matter line: ${line}`);
  }

  return {
    body,
    frontMatter: parsedFrontMatter,
  };
}

function extractCtaLabel(sectionContent: string | undefined) {
  if (!sectionContent) {
    return null;
  }

  const firstMeaningfulLine = sectionContent
    .split("\n")
    .map((line) => line.trim())
    .find(Boolean);

  return firstMeaningfulLine
    ? stripMarkdownFormatting(firstMeaningfulLine)
    : null;
}

function extractRelatedReading(sectionContent: string | undefined) {
  if (!sectionContent) {
    return [];
  }

  return sectionContent
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .flatMap<ArticleRelatedReadingLink>((line) => {
      const match = /^-\s+\[([^\]]+)\]\(([^)]+)\)$/.exec(line);

      if (!match) {
        return [];
      }

      const [, title, href] = match;
      const resolvedHref = resolveMarkdownHref(href);
      const slug = resolvedHref.startsWith("/articles/")
        ? resolvedHref.replace("/articles/", "")
        : null;

      return [
        {
          href: resolvedHref,
          slug,
          title,
        },
      ];
    });
}

function extractHeadings(markdown: string) {
  const resolveHeadingId = createHeadingIdResolver();
  const headings: ArticleHeading[] = [];

  for (const line of markdown.split("\n")) {
    const match = /^(##|###)\s+(.+)$/.exec(line.trim());

    if (!match) {
      continue;
    }

    const level = match[1].length as 2 | 3;
    const text = stripMarkdownFormatting(match[2]).trim();

    headings.push({
      id: resolveHeadingId(text),
      level,
      text,
    });
  }

  return headings;
}

function extractFaqItems(markdown: string): ArticleFaqItem[] {
  const faqSectionMatch = /(?:^|\n)## FAQ\n([\s\S]*?)(?=\n##\s+|$)/.exec(markdown);

  if (!faqSectionMatch) {
    return [];
  }

  const faqItems: ArticleFaqItem[] = [];
  const questionPattern = /^###\s+(.+)$/gm;
  const faqSection = faqSectionMatch[1];
  const matches = Array.from(faqSection.matchAll(questionPattern));

  for (let index = 0; index < matches.length; index += 1) {
    const match = matches[index];
    const nextMatch = matches[index + 1];
    const answerStart = (match.index ?? 0) + match[0].length;
    const answerEnd = nextMatch?.index ?? faqSection.length;
    const answer = stripMarkdownFormatting(faqSection.slice(answerStart, answerEnd));
    const question = stripMarkdownFormatting(match[1]);

    if (question && answer) {
      faqItems.push({ answer, question });
    }
  }

  return faqItems;
}

function countWords(markdown: string) {
  const plainText = stripMarkdownFormatting(markdown)
    .replace(/[.,/#!$%^&*;:{}=\-_`~()]/g, " ")
    .trim();

  if (!plainText) {
    return 0;
  }

  return plainText.split(/\s+/).length;
}

function getReadingTimeMinutes(wordCount: number) {
  return Math.max(1, Math.ceil(wordCount / 220));
}

function buildArticle(fileName: string, markdown: string): Article {
  const { body: articleWithSections, frontMatter } = parseFrontMatter(markdown);
  const ctaMatch = CTA_SECTION_PATTERN.exec(articleWithSections);
  const relatedReadingMatch = RELATED_READING_PATTERN.exec(articleWithSections);
  const body = articleWithSections
    .replace(CTA_SECTION_PATTERN, "")
    .replace(RELATED_READING_PATTERN, "")
    .trim();
  const title = getRequiredFrontMatterString(frontMatter, "title");
  const metaTitle = getRequiredFrontMatterString(frontMatter, "meta_title");
  const metaDescription = getRequiredFrontMatterString(frontMatter, "meta_description");
  const quickAnswer = getRequiredFrontMatterString(frontMatter, "quick_answer");
  const slug = getRequiredFrontMatterString(frontMatter, "slug");
  const category = getRequiredFrontMatterString(frontMatter, "category");
  const authorName = getRequiredFrontMatterString(frontMatter, "author_name");
  const datePublished = getRequiredFrontMatterString(frontMatter, "date_published");
  const dateModified = getRequiredFrontMatterString(frontMatter, "date_modified");
  const tags = getFrontMatterList(frontMatter, "tags");
  const intent = getOptionalFrontMatterString(frontMatter, "intent");
  const reviewedBy = getOptionalFrontMatterString(frontMatter, "reviewed_by");
  const status = getOptionalFrontMatterString(frontMatter, "status");
  const wordCount = countWords(body);

  return {
    authorName,
    body,
    category,
    ctaLabel: extractCtaLabel(ctaMatch?.[1]),
    dateModified,
    datePublished,
    excerpt: metaDescription,
    faqItems: extractFaqItems(body),
    headings: extractHeadings(body),
    intent,
    metaDescription,
    metaTitle,
    quickAnswer,
    readingTimeMinutes: getReadingTimeMinutes(wordCount),
    relatedReading: extractRelatedReading(relatedReadingMatch?.[1]),
    reviewedBy,
    slug,
    sourceFileName: fileName,
    status,
    tags,
    title,
    wordCount,
  };
}

function getRequiredFrontMatterString(
  frontMatter: ParsedFrontMatter,
  key: Exclude<ArticleFrontMatterKey, "tags">,
) {
  const value = frontMatter[key];

  if (typeof value !== "string" || !value.trim()) {
    throw new Error(`Missing required front matter field "${key}".`);
  }

  return value;
}

function getOptionalFrontMatterString(
  frontMatter: ParsedFrontMatter,
  key: Exclude<ArticleFrontMatterKey, "tags">,
) {
  const value = frontMatter[key];
  return typeof value === "string" && value.trim() ? value : null;
}

function getFrontMatterList(frontMatter: ParsedFrontMatter, key: "tags") {
  const value = frontMatter[key];

  if (!Array.isArray(value)) {
    return [];
  }

  return value.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
}

const readArticles = cache(async () => {
  const articles = await Promise.all(
    ARTICLE_FILE_NAMES.map(async (fileName) => {
      const fullPath = path.join(ARTICLES_DIRECTORY, fileName);
      const markdown = await fs.readFile(fullPath, "utf8");

      return buildArticle(fileName, markdown);
    }),
  );

  return articles;
});

function toSummary(article: Article): ArticleSummary {
  return {
    authorName: article.authorName,
    category: article.category,
    dateModified: article.dateModified,
    datePublished: article.datePublished,
    excerpt: article.excerpt,
    intent: article.intent,
    metaDescription: article.metaDescription,
    metaTitle: article.metaTitle,
    quickAnswer: article.quickAnswer,
    readingTimeMinutes: article.readingTimeMinutes,
    reviewedBy: article.reviewedBy,
    slug: article.slug,
    sourceFileName: article.sourceFileName,
    status: article.status,
    tags: article.tags,
    title: article.title,
    wordCount: article.wordCount,
  };
}

export function formatArticleDate(value: string) {
  return new Intl.DateTimeFormat("en-US", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
    year: "numeric",
  }).format(new Date(`${value}T00:00:00Z`));
}

export async function getAllArticles() {
  return readArticles();
}

export async function getAllArticleSummaries() {
  const articles = await readArticles();
  return articles.map(toSummary);
}

export async function getFeaturedArticles(limit = 3) {
  const summaries = await getAllArticleSummaries();
  return summaries.slice(0, limit);
}

export async function getArticleBySlug(slug: string) {
  const articles = await readArticles();
  return articles.find((article) => article.slug === slug) ?? null;
}

export async function getRelatedArticleSummaries(article: Article, limit = 3) {
  const articles = await readArticles();
  const relatedArticles: ArticleSummary[] = [];
  const seenSlugs = new Set<string>();

  for (const item of article.relatedReading) {
    if (!item.slug || item.slug === article.slug || seenSlugs.has(item.slug)) {
      continue;
    }

    const match = articles.find((candidate) => candidate.slug === item.slug);

    if (!match) {
      continue;
    }

    seenSlugs.add(match.slug);
    relatedArticles.push(toSummary(match));

    if (relatedArticles.length >= limit) {
      return relatedArticles;
    }
  }

  for (const candidate of articles) {
    if (candidate.slug === article.slug || seenSlugs.has(candidate.slug)) {
      continue;
    }

    if (
      candidate.category !== article.category &&
      !candidate.tags.some((tag) => article.tags.includes(tag))
    ) {
      continue;
    }

    seenSlugs.add(candidate.slug);
    relatedArticles.push(toSummary(candidate));

    if (relatedArticles.length >= limit) {
      break;
    }
  }

  return relatedArticles;
}
