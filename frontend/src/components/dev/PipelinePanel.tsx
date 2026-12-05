import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import type {
  ErrorReply,
  InboxBody,
  InboxReply,
  ResetReply,
  ServiceName,
  ServiceStatus,
  ServicesReply,
  StartOptions,
} from "@/dev/types";

async function api<T>(path: string, body?: object): Promise<T> {
  const response = await fetch(`/api/dev/${path}`, {
    method: body ? "POST" : "GET",
    headers: body ? { "content-type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = (await response.json().catch(() => ({}))) as T & Partial<ErrorReply>;
  if (!response.ok) throw new Error(describe(data.error ?? `HTTP ${response.status}`));
  return data;
}

function describe(error: string): string {
  return error === "store_missing" ? 'No store yet: press "Reset demo store" first.' : error;
}

const SERVICE_INFO: Record<ServiceName, { title: string; hint: string }> = {
  intake: { title: "Intake", hint: "Turns inbox messages into requests (needs Ollama)." },
  generator: { title: "Message generator", hint: "Writes radio-style messages into the inbox." },
  simulator: { title: "Drone simulator", hint: "Flies approved flights and reports them." },
};

export function PipelinePanel() {
  const queryClient = useQueryClient();
  const { data, error } = useQuery({
    queryKey: ["dev", "services"],
    queryFn: () => api<ServicesReply>("services"),
    refetchInterval: 2000,
  });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["dev", "services"] });

  return (
    <div className="mx-auto grid max-w-5xl gap-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">Pipeline</h1>
        <Link to="/" className="text-sm underline underline-offset-4">
          Open dashboard
        </Link>
      </div>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error.message}
        </p>
      )}
      <DbCard db={data?.db} refresh={refresh} />
      <InboxCard refresh={refresh} />
      <div className="grid gap-4 md:grid-cols-3">
        {(["intake", "generator", "simulator"] as const).map((name) => (
          <ServiceCard
            key={name}
            name={name}
            status={data?.services.find((s) => s.name === name)}
            refresh={refresh}
          />
        ))}
      </div>
    </div>
  );
}

function DbCard({ db, refresh }: { db?: ServicesReply["db"]; refresh: () => void }) {
  const reset = useMutation({
    mutationFn: () => api<ResetReply>("reset", {}),
    onSettled: refresh,
  });
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
        <CardTitle className="text-base">Store</CardTitle>
        {db && (
          <Badge variant={db.exists ? "default" : "destructive"}>
            {db.exists ? "exists" : "missing"}
          </Badge>
        )}
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        <code className="break-all text-xs text-muted-foreground">{db?.path ?? "..."}</code>
        <div>
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button variant="outline" size="sm" disabled={reset.isPending}>
                {reset.isPending ? "Resetting..." : "Reset demo store"}
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Reset the demo store?</AlertDialogTitle>
                <AlertDialogDescription>
                  Stops all services, deletes the store file and rebuilds it from the knowledge base
                  and the demo seed. All requests, flights and inbox messages are lost.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction onClick={() => reset.mutate()}>Reset</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
        {reset.error && (
          <p role="alert" className="text-destructive">
            {reset.error.message}
          </p>
        )}
        {reset.data && (
          <div className="grid gap-2">
            <p className={reset.data.ok ? "font-semibold" : "font-semibold text-destructive"}>
              {reset.data.ok ? "Store rebuilt." : "Reset failed."}
            </p>
            {reset.data.steps.map((step, index) => (
              <div key={index} className="rounded border p-2">
                <p className="font-mono text-xs">
                  {step.cmd} {"->"} exit {String(step.code)}
                </p>
                {step.output && (
                  <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap text-xs text-muted-foreground">
                    {step.output}
                  </pre>
                )}
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function InboxCard({ refresh }: { refresh: () => void }) {
  const [text, setText] = useState("");
  const [burst, setBurst] = useState("10");
  const [rows, setRows] = useState<InboxReply["inserted"]>([]);
  const send = useMutation({
    mutationFn: (body: InboxBody) => api<InboxReply>("inbox", body),
    onSuccess: (reply, body) => {
      setRows((old) => [...reply.inserted, ...old].slice(0, 50));
      if ("text" in body && reply.ok) setText("");
    },
    onSettled: refresh,
  });
  const burstCount = Number(burst);
  const burstValid = Number.isInteger(burstCount) && burstCount >= 1 && burstCount <= 50;
  const failure = send.error?.message ?? (send.data && !send.data.ok ? send.data.error : undefined);
  return (
    <Card>
      <CardHeader className="space-y-0">
        <CardTitle className="text-base">Inbox</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        <form
          className="grid gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (text.trim()) send.mutate({ text });
          }}
        >
          <Textarea
            aria-label="Message text"
            value={text}
            maxLength={1000}
            placeholder="need 3 bandages at the north well"
            onChange={(event) => setText(event.target.value)}
          />
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" size="sm" disabled={!text.trim() || send.isPending}>
              Send
            </Button>
            <span className="mx-2 text-muted-foreground">or</span>
            <Input
              aria-label="Burst size"
              type="number"
              min={1}
              max={50}
              className="h-8 w-20"
              value={burst}
              onChange={(event) => setBurst(event.target.value)}
            />
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!burstValid || send.isPending}
              onClick={() => send.mutate({ burst: burstCount })}
            >
              Burst
            </Button>
          </div>
        </form>
        {failure && (
          <p role="alert" className="text-destructive">
            {describe(failure)}
          </p>
        )}
        {rows.length > 0 && (
          <ul className="max-h-40 overflow-auto rounded border p-2 text-xs">
            {rows.map((row) => (
              <li key={row.id}>
                <span className="font-mono text-muted-foreground">#{row.id}</span> {row.text}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function ServiceCard({
  name,
  status,
  refresh,
}: {
  name: ServiceName;
  status?: ServiceStatus;
  refresh: () => void;
}) {
  const [speed, setSpeed] = useState("60");
  const [pace, setPace] = useState("8");
  const start = useMutation({
    mutationFn: (options: StartOptions) => api<ServiceStatus>(`services/${name}/start`, options),
    onSettled: refresh,
  });
  const stop = useMutation({
    mutationFn: () => api<ServiceStatus>(`services/${name}/stop`, {}),
    onSettled: refresh,
  });
  const log = status?.log ?? [];
  const logRef = useRef<HTMLPreElement>(null);
  const last = log.at(-1);
  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [log.length, last]);

  const options: StartOptions =
    name === "simulator"
      ? { speed: Number(speed) }
      : name === "generator"
        ? { pace: Number(pace) }
        : {};
  const valid = Object.values(options).every((v) => Number.isFinite(v) && v > 0);
  const running = status?.running ?? false;
  const info = SERVICE_INFO[name];
  const error = start.error?.message ?? stop.error?.message;

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
        <CardTitle className="text-base">{info.title}</CardTitle>
        <Badge variant={running ? "default" : "secondary"}>
          {running
            ? `running${status?.pid ? ` · pid ${status.pid}` : ""}`
            : status?.exitCode === null
              ? "stopped"
              : status?.exitCode !== undefined
                ? `exited (${String(status.exitCode)})`
                : "stopped"}
        </Badge>
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        <p className="text-xs text-muted-foreground">{info.hint}</p>
        {name === "simulator" && (
          <label className="flex items-center gap-2">
            Speed
            <Input
              type="number"
              min={0.01}
              className="h-8 w-24"
              value={speed}
              onChange={(event) => setSpeed(event.target.value)}
            />
          </label>
        )}
        {name === "generator" && (
          <label className="flex items-center gap-2">
            Pace (s)
            <Input
              type="number"
              min={0.01}
              className="h-8 w-24"
              value={pace}
              onChange={(event) => setPace(event.target.value)}
            />
          </label>
        )}
        <div className="flex gap-2">
          <Button
            size="sm"
            disabled={running || !valid || start.isPending}
            onClick={() => start.mutate(options)}
          >
            Start
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!running || stop.isPending}
            onClick={() => stop.mutate()}
          >
            Stop
          </Button>
        </div>
        {error && (
          <p role="alert" className="text-destructive">
            {describe(error)}
          </p>
        )}
        <pre
          ref={logRef}
          aria-label={`${info.title} log`}
          className="h-48 overflow-auto whitespace-pre-wrap break-all rounded border bg-muted/40 p-2 font-mono text-xs"
        >
          {log.length ? log.join("\n") : "No output yet."}
        </pre>
      </CardContent>
    </Card>
  );
}
