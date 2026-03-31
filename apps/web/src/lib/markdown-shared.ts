const EXTERNAL_HREF_PATTERN = /^(https?:|mailto:|tel:)/i;

export function normalizeMarkdown(markdown: string) {
  return markdown.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
}

export function slugifyHeading(text: string) {
  const slug = text
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, "")
    .trim()
    .replace(/\s+/g, "-")
    .replace(/-+/g, "-");

  return slug || "section";
}

export function createHeadingIdResolver() {
  const seenCounts = new Map<string, number>();

  return (text: string) => {
    const baseId = slugifyHeading(text);
    const nextCount = (seenCounts.get(baseId) ?? 0) + 1;

    seenCounts.set(baseId, nextCount);
    return nextCount === 1 ? baseId : `${baseId}-${nextCount}`;
  };
}

export function resolveMarkdownHref(href: string) {
  if (!href) {
    return href;
  }

  if (EXTERNAL_HREF_PATTERN.test(href) || href.startsWith("#")) {
    return href;
  }

  const normalizedHref = href.replace(/\\/g, "/");

  if (normalizedHref.endsWith(".md")) {
    const segments = normalizedHref.split("/");
    const filename = segments[segments.length - 1];
    const slug = filename.replace(/\.md$/, "");

    return slug ? `/articles/${slug}` : href;
  }

  return normalizedHref;
}

export function stripMarkdownFormatting(value: string) {
  return value
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\*([^*]+)\*/g, "$1")
    .replace(/^>\s?/gm, "")
    .replace(/^\s*[-*+]\s+/gm, "")
    .replace(/^\s*\d+\.\s+/gm, "")
    .replace(/\s+/g, " ")
    .trim();
}
