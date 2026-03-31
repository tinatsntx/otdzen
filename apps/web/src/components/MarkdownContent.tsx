import Link from "next/link";
import { Fragment, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { createHeadingIdResolver, resolveMarkdownHref } from "@/lib/markdown-shared";

type MarkdownBlock =
  | { type: "blockquote"; blocks: MarkdownBlock[] }
  | { type: "heading"; id: string; level: 2 | 3; text: string }
  | { type: "ordered-list"; items: string[] }
  | { type: "paragraph"; text: string }
  | { type: "thematic-break" }
  | { type: "unordered-list"; items: string[] };

function isHeading(line: string) {
  return /^(##|###)\s+/.test(line.trim());
}

function isBlockquote(line: string) {
  return /^\s*>\s?/.test(line);
}

function isUnorderedListItem(line: string) {
  return /^\s*-\s+/.test(line);
}

function isOrderedListItem(line: string) {
  return /^\s*\d+\.\s+/.test(line);
}

function isThematicBreak(line: string) {
  return /^\s*---+\s*$/.test(line);
}

function isBlockBoundary(line: string) {
  return (
    isHeading(line) ||
    isBlockquote(line) ||
    isUnorderedListItem(line) ||
    isOrderedListItem(line) ||
    isThematicBreak(line)
  );
}

function parseMarkdownBlocks(markdown: string): MarkdownBlock[] {
  const lines = markdown.split("\n");
  const resolveHeadingId = createHeadingIdResolver();
  const blocks: MarkdownBlock[] = [];
  let index = 0;

  while (index < lines.length) {
    const currentLine = lines[index];

    if (!currentLine.trim()) {
      index += 1;
      continue;
    }

    if (isThematicBreak(currentLine)) {
      blocks.push({ type: "thematic-break" });
      index += 1;
      continue;
    }

    const headingMatch = /^(##|###)\s+(.+)$/.exec(currentLine.trim());

    if (headingMatch) {
      const text = headingMatch[2].trim();

      blocks.push({
        id: resolveHeadingId(text),
        level: headingMatch[1].length as 2 | 3,
        text,
        type: "heading",
      });

      index += 1;
      continue;
    }

    if (isBlockquote(currentLine)) {
      const quotedLines: string[] = [];

      while (index < lines.length && isBlockquote(lines[index])) {
        quotedLines.push(lines[index].replace(/^\s*>\s?/, ""));
        index += 1;
      }

      blocks.push({
        blocks: parseMarkdownBlocks(quotedLines.join("\n")),
        type: "blockquote",
      });

      continue;
    }

    if (isUnorderedListItem(currentLine)) {
      const items: string[] = [];

      while (index < lines.length && isUnorderedListItem(lines[index])) {
        items.push(lines[index].replace(/^\s*-\s+/, "").trim());
        index += 1;
      }

      blocks.push({ items, type: "unordered-list" });
      continue;
    }

    if (isOrderedListItem(currentLine)) {
      const items: string[] = [];

      while (index < lines.length && isOrderedListItem(lines[index])) {
        items.push(lines[index].replace(/^\s*\d+\.\s+/, "").trim());
        index += 1;
      }

      blocks.push({ items, type: "ordered-list" });
      continue;
    }

    const paragraphLines: string[] = [];

    while (
      index < lines.length &&
      lines[index].trim() &&
      !isBlockBoundary(lines[index])
    ) {
      paragraphLines.push(lines[index].trim());
      index += 1;
    }

    blocks.push({
      text: paragraphLines.join(" "),
      type: "paragraph",
    });
  }

  return blocks;
}

function renderInlineMarkdown(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let remainingText = text;
  let tokenIndex = 0;

  const patterns = [
    { regex: /\[([^\]]+)\]\(([^)]+)\)/, type: "link" as const },
    { regex: /\*\*([^*]+)\*\*/, type: "strong" as const },
    { regex: /`([^`]+)`/, type: "code" as const },
    { regex: /\*([^*]+)\*/, type: "emphasis" as const },
  ];

  while (remainingText.length > 0) {
    let earliestMatch:
      | {
          match: RegExpExecArray;
          type: (typeof patterns)[number]["type"];
        }
      | null = null;

    for (const pattern of patterns) {
      const match = pattern.regex.exec(remainingText);

      if (!match) {
        continue;
      }

      if (!earliestMatch || match.index < earliestMatch.match.index) {
        earliestMatch = {
          match,
          type: pattern.type,
        };
      }
    }

    if (!earliestMatch) {
      nodes.push(remainingText);
      break;
    }

    const { match, type } = earliestMatch;

    if (match.index > 0) {
      nodes.push(remainingText.slice(0, match.index));
    }

    const key = `${keyPrefix}-${tokenIndex}`;

    if (type === "link") {
      const resolvedHref = resolveMarkdownHref(match[2]);
      const linkContents = renderInlineMarkdown(match[1], `${key}-label`);
      const isExternalLink =
        /^https?:/i.test(resolvedHref) || /^mailto:/i.test(resolvedHref);

      nodes.push(
        isExternalLink ? (
          <a
            key={key}
            href={resolvedHref}
            target={resolvedHref.startsWith("http") ? "_blank" : undefined}
            rel={resolvedHref.startsWith("http") ? "noreferrer" : undefined}
            className="font-medium text-[var(--brand-teal)] underline decoration-[rgba(18,181,203,0.28)] underline-offset-4 transition hover:text-[var(--brand-navy)]"
          >
            {linkContents}
          </a>
        ) : (
          <Link
            key={key}
            href={resolvedHref}
            className="font-medium text-[var(--brand-teal)] underline decoration-[rgba(18,181,203,0.28)] underline-offset-4 transition hover:text-[var(--brand-navy)]"
          >
            {linkContents}
          </Link>
        ),
      );
    }

    if (type === "strong") {
      nodes.push(
        <strong key={key} className="font-semibold text-[var(--brand-navy)]">
          {renderInlineMarkdown(match[1], `${key}-strong`)}
        </strong>,
      );
    }

    if (type === "code") {
      nodes.push(
        <code
          key={key}
          className="rounded-lg bg-[var(--surface-muted)] px-2 py-1 text-[0.95em] font-medium text-[var(--brand-navy)]"
        >
          {match[1]}
        </code>,
      );
    }

    if (type === "emphasis") {
      nodes.push(
        <em key={key} className="italic text-[var(--brand-navy)]">
          {renderInlineMarkdown(match[1], `${key}-emphasis`)}
        </em>,
      );
    }

    remainingText = remainingText.slice(match.index + match[0].length);
    tokenIndex += 1;
  }

  return nodes;
}

function renderList(
  items: string[],
  ordered: boolean,
  keyPrefix: string,
) {
  const ListTag = ordered ? "ol" : "ul";

  return (
    <ListTag
      className={cn(
        "space-y-3 pl-6 text-base leading-8 text-[var(--brand-slate)]",
        ordered ? "list-decimal" : "list-disc",
      )}
    >
      {items.map((item, index) => (
        <li key={`${keyPrefix}-${index}`}>
          {renderInlineMarkdown(item, `${keyPrefix}-${index}`)}
        </li>
      ))}
    </ListTag>
  );
}

function renderBlock(block: MarkdownBlock, index: number): ReactNode {
  if (block.type === "heading") {
    if (block.level === 2) {
      return (
        <h2
          key={block.id}
          id={block.id}
          className="scroll-mt-28 text-2xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-[2rem]"
        >
          {renderInlineMarkdown(block.text, `heading-${index}`)}
        </h2>
      );
    }

    return (
      <h3
        key={block.id}
        id={block.id}
        className="scroll-mt-28 text-xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-2xl"
      >
        {renderInlineMarkdown(block.text, `heading-${index}`)}
      </h3>
    );
  }

  if (block.type === "paragraph") {
    return (
      <p key={`paragraph-${index}`} className="text-base leading-8 text-[var(--brand-slate)] sm:text-[1.05rem]">
        {renderInlineMarkdown(block.text, `paragraph-${index}`)}
      </p>
    );
  }

  if (block.type === "unordered-list") {
    return (
      <Fragment key={`unordered-list-${index}`}>
        {renderList(block.items, false, `unordered-list-${index}`)}
      </Fragment>
    );
  }

  if (block.type === "ordered-list") {
    return (
      <Fragment key={`ordered-list-${index}`}>
        {renderList(block.items, true, `ordered-list-${index}`)}
      </Fragment>
    );
  }

  if (block.type === "blockquote") {
    return (
      <blockquote
        key={`blockquote-${index}`}
        className="rounded-[1.6rem] border border-[rgba(18,181,203,0.18)] bg-[linear-gradient(180deg,rgba(255,255,255,0.98),rgba(234,246,248,0.92))] px-5 py-5 shadow-[0_22px_50px_rgba(15,23,42,0.06)] sm:px-7 sm:py-6"
      >
        <div className="space-y-4">
          {block.blocks.map((childBlock, childIndex) =>
            renderBlock(childBlock, childIndex),
          )}
        </div>
      </blockquote>
    );
  }

  return (
    <hr
      key={`thematic-break-${index}`}
      className="border-t border-[var(--border-soft)]"
    />
  );
}

export function MarkdownContent({
  className,
  content,
}: {
  className?: string;
  content: string;
}) {
  const blocks = parseMarkdownBlocks(content);

  return (
    <div className={cn("space-y-6", className)}>
      {blocks.map((block, index) => renderBlock(block, index))}
    </div>
  );
}
