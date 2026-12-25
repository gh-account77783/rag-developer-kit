import React from "react";
import type { ApiClient } from "./api";
import { Problem, Table } from "./components";
import { reason } from "./documents";
import type { Overview } from "./types";

const SERVICES: Record<string, string> = {
  "storage-capacity": "Disk space", "private-files": "Uploaded files", chroma: "Search index", neo4j: "Graph",
  embedding: "Search model", "hash-embedding": "Search model", "answer-provider": "Answer model",
  reranker: "Ranking model", "local-reranker": "Ranking model", "bedrock-reranker": "Ranking model",
  "nvidia-reranker": "Ranking model", "cohere-reranker": "Ranking model", redis: "Remembered answers (Redis)",
  worker: "Reading new files (worker)", "rag-engines": "Search",
};
/** What a problem means, and what to do about it on the server. */
const HELP: Record<string, [string, string]> = {
  worker: ["New files stay on “Processing” until it runs again.", "./ragdev restart worker"],
  redis: ["Every question is answered anew. Request limits still hold, but their counts start again when the server restarts.", "./ragdev restart redis"],
  chroma: ["Nothing can be found.", "./ragdev restart chroma"], neo4j: ["Nothing can be found.", "./ragdev restart neo4j"],
  "storage-capacity": ["The disk is nearly full, so new files are refused.", "df -h"],
  "private-files": ["The folder with the originals cannot be used.", "./ragdev admin doctor"],
};
const MODEL_HELP: [string, string] = ["Its last use failed. The reason is in the table below.", "./ragdev admin models"];

function State({name, works}: {name: string; works: boolean}) {
  const [text, command] = HELP[name] ?? MODEL_HELP;
  return <><Badge good={works} yes="Working" no="Problem" />{!works && <small>{text} On the server: <code>{command}</code></small>}</>;
}
const USES: Record<string, string> = {
  answers: "Answering", checks: "Checking answers", search: "Searching", ranking: "Ranking what was found", facts: "Connecting facts",
};

const MODEL_PROBLEMS: Record<string, string> = {
  provider_authentication_error: "The provider rejected the key.", embedding_authentication_error: "The provider rejected the key.",
  model_not_found: "The provider does not know this model.", embedding_model_not_found: "The provider does not know this model.",
  provider_rate_limited: "The provider is limiting requests.", provider_timeout: "The provider took too long.",
  embedding_dimension_mismatch: "Its vectors have another size than the settings say.",
};

function LastUse({last}: {last: Overview["models"][number]["last"]}) {
  if (!last) return <span className="muted">Not used yet</span>;
  return <><Badge good={!last.code} yes="Worked" no="Failed" />
    {last.code && <small> {MODEL_PROBLEMS[last.code] ?? "The provider did not answer properly."} Since {
      new Date(last.since).toLocaleString()}.</small>}</>;
}

function Badge({good, yes, no}: {good: boolean; yes: string; no: string}) {
  return <span className={`badge ${good ? "ready" : "failed"}`}>{good ? yes : no}</span>;
}

export function AdminPage({api, message, onError}: {
  api: ApiClient; message: (error: unknown) => string; onError: (error: unknown) => void;
}) {
  const [found, setFound] = React.useState<Overview | null>(null);
  const [seen, setSeen] = React.useState("");
  const [problem, setProblem] = React.useState("");
  const [round, setRound] = React.useState(0);
  const [busy, setBusy] = React.useState(false);
  const [switching, setSwitching] = React.useState(false);
  async function change(what: "facts" | "checks", on: boolean) {
    setSwitching(true);
    try { await api.post(`/api/admin/${what}`, {on}); setRound(value => value + 1); }
    catch (error) { onError(error); setProblem(message(error)); }
    finally { setSwitching(false); }
  }
  React.useEffect(() => {
    const controller = new AbortController();
    setBusy(true);
    api.post<Overview>("/api/admin", {}, controller.signal).then(value => { setFound(value); setSeen(new Date().toLocaleTimeString()); setProblem(""); })
      .catch(error => { if (!controller.signal.aborted) { onError(error); setProblem(message(error)); } })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [round]);

  const {files, facts, checks, people} = found ?? {};
  return <main className="library"><div className="section-heading"><h1>Admin</h1>
      {seen && <span className="as-of">As of {seen}</span>}<button type="button" className="secondary small" disabled={busy} onClick={() => setRound(round + 1)}>Refresh</button></div>
    {problem && <Problem text={problem} onRetry={() => setRound(round + 1)} />}
    {!found && !problem && <p className="muted" role="status">Loading…</p>}
    {found && problem && <p className="notice outdated">What follows is from {seen} and may have changed since.</p>}
    {found && <div className={problem ? "old" : undefined}>
      <section className="collection"><h2>Health</h2>
        <Table head={["Part", "State"]} rows={found.services.map(item => [SERVICES[item.name] ?? item.name,
          <State name={item.name} works={item.works} />])} /></section>
      <section className="collection"><h2>Models</h2>
        {found.models.some(item => item.model) ? <><Table head={["Job", "Model", "Runs on", "Last use"]} rows={found.models.map(item =>
            [USES[item.use] ?? item.use, item.model || "None. Words are compared, meaning is not", item.where === "this computer" ? "This computer" : item.where,
            item.model ? <LastUse last={item.last} /> : ""])} />
          <p className="hint">To test each one, run <code>./ragdev admin models</code> on the server.</p></>
          : <p className="muted">None. Files are searched by comparing words, and answers are copied sentences.</p>}
        {checks?.configured && found.models.some(item => item.model) && <p><button type="button" className="secondary small" disabled={switching || busy}
          onClick={() => void change("checks", !checks.on)}>{checks.on ? "Stop checking answers" : "Check answers"}</button>
          <span className="hint"> {checks.on ? <>Each sentence of an answer is checked against its passages
            {found.models.some(item => item.use === "checks") ? "." : ", by the answering model."}</>
            : "Answers are quicker, but their sentences are not checked."}</span></p>}</section>
      <section className="collection"><h2>Documents</h2>
        <p>{files!.ready} ready, {files!.processing} being processed, {files!.failed} failed</p>
        {facts && <p>{facts.on || facts.facts ? <>{facts.facts} connected facts from {facts.done} {facts.done === 1 ? "passage" : "passages"}
          {facts.pending ? `, ${facts.pending} ${facts.pending === 1 ? "passage" : "passages"} waiting` : ""}{facts.failed ? `, ${facts.failed} failed` : ""}
          {facts.on ? "" : "; new files are not connected"}</> : "Connected facts are off"}</p>}
        {facts?.configured && <p><button type="button" className="secondary small" disabled={switching || busy}
          onClick={() => void change("facts", !facts.on)}>{facts.on ? "Stop connecting facts" : "Connect facts in new files"}</button>
          <span className="hint"> {facts.on ? "The model reads new files for facts, about one request for each passage."
            : "Files can be searched either way. Turning it on also connects the files added meanwhile."}</span></p>}
        {!!found.failures.length && <Table head={["Failed file", "Why"]}
          rows={found.failures.map(item => [item.name, reason(item.error_code)])} />}</section>
      <section className="collection"><h2>Questions in the last {found.use.days} days</h2>
        {found.use.callers.length ? <><Table head={["Asked by", "Questions", "No answer found", "Failed", "From memory", "Average time", "Tokens"]}
            rows={found.use.callers.map(item => [item.app ? `App ${item.app}` : "People, on these pages and through MCP", item.asked.toLocaleString(),
              item.unanswered.toLocaleString(), item.failed.toLocaleString(), item.remembered.toLocaleString(),
              item.seconds === null ? "–" : `${item.seconds} s`, item.tokens.toLocaleString()])} />
          <p className="hint">The time is that of new answers. Tokens are what the model service counted for them. People are counted together, never one by one.</p></>
          : <p className="muted">None yet.</p>}</section>
      <section className="collection"><h2>People and apps</h2>
        {people ? <><Table head={["Name", "Kind", "State"]} rows={[
            ...people.accounts.map(item => [item.email, item.role === "admin" ? "Administrator" : "Reader",
              <Badge good={item.active} yes="Active" no="Off" />]),
            ...people.apps.map(item => [item.name, "App", <Badge good={item.active} yes="Active" no="Off" />])]} />
          <p className="hint">As of {new Date(people.as_of).toLocaleString()}. Add or stop them on the server
            with <code>./ragdev admin accounts create EMAIL</code>, <code>disable EMAIL</code> or <code>reset-password EMAIL</code>,
            and <code>./ragdev admin apps</code>. They also update this list.</p></>
          : <p className="muted">Run <code>./ragdev admin accounts list</code> on the server to show them here.</p>}</section>
    </div>}
  </main>;
}
