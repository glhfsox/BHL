// @vitest-environment node
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { handleDev } from "@/dev/dev-api.server";
import { KB_SKIP_FILES, isKbFileName, replaceSection, splitSections } from "@/dev/kb-sections";

const kbDir = join(process.cwd(), "..", "data", "kb");
const files = readdirSync(kbDir).filter((n) => n.endsWith(".md") && !KB_SKIP_FILES.has(n));

describe("kb sections", () => {
  it("finds the real kb files", () => expect(files.length).toBeGreaterThan(0));

  for (const name of files) {
    const text = readFileSync(join(kbDir, name), "utf8");
    it(`${name}: split then join reproduces the file`, () => {
      const { head, sections } = splitSections(name, text);
      expect(sections.length).toBeGreaterThan(0);
      expect(head + sections.map((s) => s.chunk).join("")).toBe(text);
    });
    it(`${name}: replacing a section with its own raw changes nothing`, () => {
      for (const s of splitSections(name, text).sections) {
        expect(replaceSection(text, s.slug, s.raw)).toBe(text);
      }
    });
  }

  it("keeps the next heading on its own line", () => {
    const text = "# T\n\n## A {#a}\n\nx\n\n## B {#b}\ny\n";
    const out = replaceSection(text, "a", "## A {#a}\nnew");
    expect(out).toBe("# T\n\n## A {#a}\nnew\n\n## B {#b}\ny\n");
    expect(replaceSection("## A {#a}\nx", "a", "## A {#a}\ny")).toBe("## A {#a}\ny\n");
  });

  it("does not take a fenced line for a heading", () => {
    const text = "## A {#a}\n```\n## not a heading\n```\n";
    expect(splitSections("x.md", text).sections.map((s) => s.slug)).toEqual(["a"]);
  });

  it("throws on an unknown slug", () => {
    expect(() => replaceSection("## A {#a}\n", "zzz", "## Z {#zzz}\n")).toThrow();
  });

  it("accepts only plain lowercase kb file names", () => {
    expect(isKbFileName("triage.md")).toBe(true);
    for (const bad of ["../x.md", "Triage.md", "a.txt", "README.md"]) {
      expect(isKbFileName(bad)).toBe(false);
    }
  });
});

describe("/api/dev/kb guards", () => {
  const post = (url: string, headers: Record<string, string>, body: unknown) =>
    handleDev(
      new Request(url, {
        method: "POST",
        headers: { "content-type": "application/json", ...headers },
        body: JSON.stringify(body),
      }),
      new URL(url),
    );

  it("rejects a file name outside the kb folder", async () => {
    const url = "http://localhost:5173/api/dev/kb/validate";
    const response = await post(
      url,
      { origin: "http://localhost:5173" },
      {
        file: "../etc.md",
        slug: "a",
        raw: "## A {#a}\n",
      },
    );
    expect(response.status).toBe(400);
  });

  it("rejects a foreign origin", async () => {
    const url = "http://localhost:5173/api/dev/kb";
    const response = await handleDev(
      new Request(url, { headers: { origin: "http://evil.example" } }),
      new URL(url),
    );
    expect(response.status).toBe(403);
  });
});
