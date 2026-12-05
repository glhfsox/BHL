import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { KbEditBody, KbReply, KbSaveReply, KbValidateReply } from "@/dev/types";
import { cn } from "@/lib/utils";

async function api<T>(path: string, body?: KbEditBody): Promise<T> {
  const response = await fetch(`/api/dev/${path}`, {
    method: body ? "POST" : "GET",
    headers: body ? { "content-type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = (await response.json().catch(() => ({}))) as T & { error?: string };
  // 422 carries the loader's message in the normal reply shape.
  if (!response.ok && response.status !== 422)
    throw new Error(data.error ?? `HTTP ${response.status}`);
  return data;
}

type Status = { ok: boolean; text: string; output?: string } | null;

/** Edit a knowledge-base section, validate it, save and reload the KB. */
export function KbEditor({
  file,
  section,
  onSelect,
}: {
  file: string;
  section: string;
  onSelect: (file: string, section: string) => void;
}) {
  const queryClient = useQueryClient();
  const kb = useQuery({ queryKey: ["dev", "kb"], queryFn: () => api<KbReply>("kb") });
  const files = kb.data?.files ?? [];
  const selectedFile = files.find((f) => f.name === file) ?? files.find((f) => f.sections.length);
  const selected =
    selectedFile?.sections.find((s) => s.slug === section) ?? selectedFile?.sections[0];

  const [text, setText] = useState("");
  const [status, setStatus] = useState<Status>(null);
  const original = selected?.raw ?? "";
  // Reset the editor when the selection changes (not after a save, which keeps its status).
  const selectedId = selected?.id;
  useEffect(() => {
    setText(original);
    setStatus(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const body: KbEditBody | null =
    selectedFile && selected ? { file: selectedFile.name, slug: selected.slug, raw: text } : null;

  const validate = useMutation({
    mutationFn: (b: KbEditBody) => api<KbValidateReply>("kb/validate", b),
    onSuccess: (r) =>
      setStatus({
        ok: r.ok,
        text: r.ok ? "Valid: the loader accepts this edit." : (r.error ?? ""),
      }),
    onError: (e: Error) => setStatus({ ok: false, text: e.message }),
  });
  const save = useMutation({
    mutationFn: (b: KbEditBody) => api<KbSaveReply>("kb/save", b),
    onSuccess: (r) => {
      setStatus({
        ok: r.ok,
        text: r.ok ? "Saved, loader ran." : (r.error ?? "Save failed."),
        output: r.loaderOutput,
      });
      if (r.ok) void queryClient.invalidateQueries({ queryKey: ["dev", "kb"] });
    },
    onError: (e: Error) => setStatus({ ok: false, text: e.message }),
  });
  const busy = validate.isPending || save.isPending;
  const dirty = text !== original;

  if (kb.isPending)
    return <p className="text-sm text-muted-foreground">Loading knowledge base...</p>;
  if (kb.isError)
    return <p className="text-sm text-destructive">Could not load: {kb.error.message}</p>;

  return (
    <div className="space-y-3">
      <p className="text-xs text-muted-foreground">
        Edits write data/kb/*.md on this machine (spdsslg&apos;s zone) and rerun the loader. Commit
        them through the KB owner.
      </p>
      <div className="grid gap-4 md:grid-cols-[18rem_1fr]">
        <nav aria-label="Knowledge base sections" className="space-y-3 text-sm">
          {files.map((f) => (
            <div key={f.name}>
              <div className="px-2 pb-1 font-mono text-xs font-semibold text-muted-foreground">
                {f.name}
              </div>
              <ul>
                {f.sections.map((s) => {
                  const active = s.id === selected?.id;
                  return (
                    <li key={s.id}>
                      <button
                        type="button"
                        aria-current={active ? "true" : undefined}
                        onClick={() => onSelect(f.name, s.slug)}
                        className={cn(
                          "block w-full rounded-sm px-2 py-1 text-left hover:bg-muted",
                          active && "bg-primary/10 font-semibold",
                        )}
                      >
                        <span className="block truncate">{s.title}</span>
                        <span className="block truncate font-mono text-xs text-muted-foreground">
                          {s.slug}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
        <section className="min-w-0 space-y-3">
          {selected ? (
            <>
              <div className="font-mono text-xs text-muted-foreground">{selected.id}</div>
              <Textarea
                aria-label="Section source"
                spellCheck={false}
                value={text}
                onChange={(e) => setText(e.target.value)}
                className="min-h-[28rem] font-mono text-xs leading-relaxed"
              />
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  disabled={busy || !body}
                  onClick={() => body && validate.mutate(body)}
                >
                  Validate
                </Button>
                <Button disabled={busy || !body} onClick={() => body && save.mutate(body)}>
                  Save &amp; reload KB
                </Button>
                <Button
                  variant="ghost"
                  disabled={busy || !dirty}
                  onClick={() => {
                    setText(original);
                    setStatus(null);
                  }}
                >
                  Revert
                </Button>
              </div>
              {status ? (
                <div
                  role="status"
                  className={cn(
                    "rounded-md border p-3 text-sm",
                    status.ok ? "border-green-600/40" : "border-destructive/50 text-destructive",
                  )}
                >
                  <div className="whitespace-pre-wrap">{status.text}</div>
                  {status.output ? (
                    <pre className="mt-2 overflow-x-auto font-mono text-xs text-foreground">
                      {status.output}
                    </pre>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : (
            <p className="text-sm text-muted-foreground">No sections found.</p>
          )}
        </section>
      </div>
    </div>
  );
}
