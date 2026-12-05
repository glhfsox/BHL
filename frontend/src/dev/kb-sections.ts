import type { KbSection } from "./types";

// Splits a knowledge-base file into sections the way data/kb/load_kb.py does
// (_split_sections): `## Title {#slug}` headings, fenced code never starts a section.

// Same as the loader's SKIP_FILES.
export const KB_SKIP_FILES = new Set(["README.md"]);

const HEADING = /^## (.+?) \{#([a-z0-9]+(?:-[a-z0-9]+)*)\}\s*$/;

export function isKbFileName(name: string): boolean {
  return /^[a-z_]+\.md$/.test(name) && !KB_SKIP_FILES.has(name);
}

/** A section plus the exact bytes it occupies in the file (trailing blank lines included). */
export interface KbChunk extends KbSection {
  chunk: string;
}

function lines(text: string): string[] {
  return text.match(/[^\r\n]*(?:\r\n|\n|\r)|[^\r\n]+/g) ?? [];
}

export function splitSections(
  fileName: string,
  text: string,
): { head: string; sections: KbChunk[] } {
  let head = "";
  const found: { title: string; slug: string; parts: string[] }[] = [];
  let inFence = false;
  let current: (typeof found)[number] | null = null;
  for (const line of lines(text)) {
    if (/^```/.test(line)) inFence = !inFence;
    if (!inFence && line.startsWith("## ")) {
      const m = HEADING.exec(line.replace(/\n$/, ""));
      if (!m) throw new Error(`${fileName}: a section heading needs a stable id: ${line.trim()}`);
      current = { title: m[1]!.trim(), slug: m[2]!, parts: [line] };
      found.push(current);
    } else if (current) current.parts.push(line);
    else head += line;
  }
  const sections = found.map((s) => {
    const chunk = s.parts.join("");
    return {
      id: `kb/${fileName}#${s.slug}`,
      slug: s.slug,
      title: s.title,
      raw: chunk.trimEnd() + "\n",
      chunk,
    };
  });
  return { head, sections };
}

/** The file text with one section replaced; its trailing blank lines and the file's line endings stay. */
export function replaceSection(text: string, slug: string, raw: string): string {
  const { head, sections } = splitSections("file.md", text);
  if (!sections.some((s) => s.slug === slug)) throw new Error(`unknown section ${slug}`);
  const crlf = text.includes("\r\n");
  let body = raw.replace(/\r\n|\r/g, "\n").trimEnd();
  if (crlf) body = body.replace(/\n/g, "\r\n");
  const eol = crlf ? "\r\n" : "\n";
  return (
    head +
    sections
      .map((s) => {
        if (s.slug !== slug) return s.chunk;
        const tail = s.chunk.slice(s.chunk.trimEnd().length);
        return body + (tail || eol);
      })
      .join("")
  );
}
