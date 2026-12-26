import React from "react";

/**
 * Zero-dependency, XSS-safe Markdown renderer styled like a modern ChatGPT message.
 * - Renders headings, paragraphs, bullet/ordered lists, responsive tables,
 *   blockquotes, horizontal rules, code blocks, bold, italic, inline code, links.
 * - Strips raw <svg>...</svg> markup and standalone HTML/SVG placeholders safely.
 * - Never uses dangerouslySetInnerHTML.
 */

function stripTechnicalArtifacts(raw: string): string {
  return raw
    // Remove complete <svg>...</svg> blocks (case-insensitive, multiline)
    .replace(/<svg[\s\S]*?<\/svg>/gi, "")
    // Remove self-closing <svg ... /> or stray svg tags
    .replace(/<\/?svg\b[^>]*\/?>/gi, "")
    // Remove fenced ```svg ... ``` blocks
    .replace(/```svg[\s\S]*?```/gi, "")
    // Remove HTML comments
    .replace(/<!--[\s\S]*?-->/g, "")
    // Normalize CRLF line endings
    .replace(/\r\n/g, "\n")
    // Convert HTML line breaks inside table cells or paragraphs to spaces/newlines
    .replace(/<br\s*\/?>/gi, " ")
    // Collapse excessive blank lines
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function isTableSeparatorLine(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes("-")) return false;
  // Matches | --- | :---: | ---: | or --- | ---
  return /^\|?[\s:|-]+\|?$/.test(trimmed) && /^[\s|:-]+$/.test(trimmed);
}

function splitTableRow(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
  return trimmed.split("|").map((cell) => cell.trim());
}

/**
 * Parse inline Markdown tokens (**bold**, *italic*, `code`, ~~strike~~, [text](url))
 * into safe React nodes with no visible raw syntax markers.
 */
function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  // Order matters: code first, then links, bold, strikethrough, italic
  const tokenRe =
    /(`[^`\n]+`|\[[^\]]+\]\((https?:\/\/[^\s)]+)\)|\*\*[^*\n]+\*\*|__[^_\n]+__|~~[^~\n]+~~|\*[^*\n]+\*)/g;

  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let idx = 0;

  while ((match = tokenRe.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }

    const token = match[0];
    const key = `${keyPrefix}-${idx++}`;

    if (token.startsWith("`") && token.endsWith("`")) {
      nodes.push(
        <code
          key={key}
          className="rounded-md bg-stone-100 px-1.5 py-0.5 font-mono text-[0.87em] font-medium text-stone-800 border border-stone-200/70"
        >
          {token.slice(1, -1)}
        </code>
      );
    } else if (token.startsWith("[") && match[2]) {
      const labelEnd = token.indexOf("](");
      const label = token.slice(1, labelEnd);
      nodes.push(
        <a
          key={key}
          href={match[2]}
          target="_blank"
          rel="noopener noreferrer"
          className="font-medium text-orange-600 underline decoration-orange-300 underline-offset-2 hover:text-orange-700"
        >
          {label}
        </a>
      );
    } else if (
      (token.startsWith("**") && token.endsWith("**")) ||
      (token.startsWith("__") && token.endsWith("__"))
    ) {
      nodes.push(
        <strong key={key} className="font-semibold text-stone-900">
          {renderInline(token.slice(2, -2), `${key}-b`)}
        </strong>
      );
    } else if (token.startsWith("~~") && token.endsWith("~~")) {
      nodes.push(
        <del key={key} className="text-stone-400 line-through">
          {renderInline(token.slice(2, -2), `${key}-s`)}
        </del>
      );
    } else if (token.startsWith("*") && token.endsWith("*")) {
      nodes.push(
        <em key={key} className="italic text-stone-800">
          {renderInline(token.slice(1, -1), `${key}-i`)}
        </em>
      );
    } else {
      nodes.push(token);
    }

    lastIndex = tokenRe.lastIndex;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }

  return nodes;
}

/**
 * Remove stray unbalanced markdown stars/pipes from plain text lines so users
 * never see raw formatting artifacts even if an LLM cuts a token mid-markdown.
 */
function cleanInlineText(text: string): React.ReactNode[] {
  const rendered = renderInline(text, "inline");
  return rendered.map((node, i) => {
    if (typeof node === "string") {
      return (
        <React.Fragment key={`t-${i}`}>
          {node.replace(/\*\*/g, "").replace(/^\s*\|+\s*|\s*\|+\s*$/g, "")}
        </React.Fragment>
      );
    }
    return node;
  });
}

export function ChatMessageContent({
  content,
  isUser = false,
}: {
  content: string;
  isUser?: boolean;
}) {
  // User bubbles stay clean plain conversational text
  if (isUser) {
    return (
      <div className="whitespace-pre-wrap text-[15px] leading-[1.6] font-normal">
        {content}
      </div>
    );
  }

  const cleaned = stripTechnicalArtifacts(content);
  if (!cleaned) {
    return null;
  }

  const lines = cleaned.split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    // Skip blank separator lines
    if (!trimmed) {
      i++;
      continue;
    }

    // 1. Fenced code block (```lang ... ```)
    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim().toLowerCase();
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      i++; // consume closing ```
      if (lang !== "svg" && codeLines.length > 0) {
        blocks.push(
          <pre
            key={`code-${i}`}
            className="my-3 overflow-x-auto rounded-xl bg-stone-900 p-3.5 text-[13px] leading-relaxed text-stone-100 font-mono"
          >
            <code>{codeLines.join("\n")}</code>
          </pre>
        );
      }
      continue;
    }

    // 2. Heading (#, ##, ###, ####)
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const text = headingMatch[2].trim();
      const sizeClass =
        level === 1
          ? "text-[18px] font-bold text-stone-900 mt-4 first:mt-0 mb-2"
          : level === 2
          ? "text-[16.5px] font-bold text-stone-900 mt-4 first:mt-0 mb-1.5"
          : level === 3
          ? "text-[15.5px] font-semibold text-stone-900 mt-3.5 first:mt-0 mb-1"
          : "text-[15px] font-semibold text-stone-800 mt-3 first:mt-0 mb-1";
      blocks.push(
        <div key={`h-${i}`} className={sizeClass}>
          {cleanInlineText(text)}
        </div>
      );
      i++;
      continue;
    }

    // 3. Horizontal rule (---, ***, ___)
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      blocks.push(<hr key={`hr-${i}`} className="my-4 border-stone-200/80" />);
      i++;
      continue;
    }

    // 4. Markdown Table (header | next line separator | data rows)
    if (
      trimmed.includes("|") &&
      i + 1 < lines.length &&
      isTableSeparatorLine(lines[i + 1])
    ) {
      const headers = splitTableRow(trimmed);
      i += 2; // skip header + separator line
      const rows: string[][] = [];
      while (i < lines.length) {
        const rowTrim = lines[i].trim();
        if (!rowTrim || !rowTrim.includes("|")) break;
        if (isTableSeparatorLine(rowTrim)) {
          i++;
          continue;
        }
        rows.push(splitTableRow(rowTrim));
        i++;
      }

      blocks.push(
        <div
          key={`tbl-${i}`}
          className="my-3 overflow-x-auto rounded-xl border border-stone-200/90 bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
        >
          <table className="w-full min-w-[420px] border-collapse text-left text-[13.5px]">
            <thead>
              <tr className="bg-orange-50/70 border-b border-stone-200">
                {headers.map((h, hIdx) => (
                  <th
                    key={hIdx}
                    className="px-3.5 py-2.5 font-semibold text-stone-800 whitespace-nowrap"
                  >
                    {cleanInlineText(h)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {rows.map((row, rIdx) => (
                <tr
                  key={rIdx}
                  className="transition-colors hover:bg-stone-50/80"
                >
                  {headers.map((_h, cIdx) => (
                    <td
                      key={cIdx}
                      className="px-3.5 py-2.5 text-stone-700 align-top leading-snug"
                    >
                      {cleanInlineText(row[cIdx] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // 5. Blockquote (> ...)
    if (trimmed.startsWith(">")) {
      const quoteLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i++;
      }
      blocks.push(
        <blockquote
          key={`q-${i}`}
          className="my-3 border-l-[3px] border-orange-300 bg-orange-50/40 pl-3.5 pr-3 py-2 rounded-r-lg text-[14.5px] leading-relaxed text-stone-700"
        >
          {cleanInlineText(quoteLines.join(" "))}
        </blockquote>
      );
      continue;
    }

    // 6. Unordered bullet list (- , * , • )
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length) {
        const cur = lines[i].trim();
        if (/^[-*•]\s+/.test(cur)) {
          items.push(cur.replace(/^[-*•]\s+/, ""));
          i++;
        } else {
          break;
        }
      }
      blocks.push(
        <ul
          key={`ul-${i}`}
          className="my-2.5 space-y-1.5 pl-5 list-disc marker:text-orange-400 text-[15px] leading-[1.65] text-stone-800"
        >
          {items.map((item, idx) => (
            <li key={idx} className="pl-1">
              {cleanInlineText(item)}
            </li>
          ))}
        </ul>
      );
      continue;
    }

    // 7. Ordered list (1. , 2. )
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length) {
        const cur = lines[i].trim();
        if (/^\d+\.\s+/.test(cur)) {
          items.push(cur.replace(/^\d+\.\s+/, ""));
          i++;
        } else {
          break;
        }
      }
      blocks.push(
        <ol
          key={`ol-${i}`}
          className="my-2.5 space-y-1.5 pl-5 list-decimal marker:font-semibold marker:text-stone-500 text-[15px] leading-[1.65] text-stone-800"
        >
          {items.map((item, idx) => (
            <li key={idx} className="pl-1">
              {cleanInlineText(item)}
            </li>
          ))}
        </ol>
      );
      continue;
    }

    // 8. Normal paragraph (collect consecutive non-block lines)
    const paraLines: string[] = [];
    while (i < lines.length) {
      const cur = lines[i].trim();
      if (
        !cur ||
        cur.startsWith("```") ||
        cur.startsWith(">") ||
        /^#{1,4}\s+/.test(cur) ||
        /^[-*•]\s+/.test(cur) ||
        /^\d+\.\s+/.test(cur) ||
        /^(-{3,}|\*{3,}|_{3,})$/.test(cur) ||
        (cur.includes("|") &&
          i + 1 < lines.length &&
          isTableSeparatorLine(lines[i + 1]))
      ) {
        break;
      }
      paraLines.push(cur);
      i++;
    }

    if (paraLines.length > 0) {
      blocks.push(
        <p
          key={`p-${i}`}
          className="my-2.5 first:mt-0 last:mb-0 text-[15px] leading-[1.68] text-stone-800 break-words"
        >
          {cleanInlineText(paraLines.join(" "))}
        </p>
      );
    }
  }

  return <div className="space-y-0.5 text-left break-words">{blocks}</div>;
}
