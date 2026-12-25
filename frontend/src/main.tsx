import React from "react";
import { createRoot } from "react-dom/client";
import { ApiClient, ApiError, isAuthenticationLoss } from "./api";
import { AdminPage } from "./admin";
import { pageOf, quotesFrom, stageText } from "./answer";
import { DocumentsPage } from "./documents";
import { AnswerPanel, DocumentPicker, EnginePicker, Problem, SourcePanel } from "./components";
import type { Preview } from "./components";
import { message } from "./problems";
import { csrf, PAGES, pageAt, sessionChange, signInLink } from "./session";
import type { Page } from "./session";
import type { Answer, Catalog, Citation, EngineId } from "./types";
import "./style.css";

// This page speaks for the person who signed in when it was opened. Once somebody else signs in, in another
// tab, the server refuses its requests.
const session = csrf();
const api = new ApiClient(undefined, () => session);

function AskPage({active, signedOut, onSignedOut}: {active: boolean; signedOut: boolean; onSignedOut: () => void}) {
  const [catalog, setCatalog] = React.useState<Catalog | null>(null);
  const [engineId, setEngineId] = React.useState<EngineId>("graph");
  const [selected, setSelected] = React.useState<string[]>([]);
  const [filter, setFilter] = React.useState("");
  const [question, setQuestion] = React.useState("");
  const [useGraph, setUseGraph] = React.useState(true);
  const [answer, setAnswer] = React.useState<Answer | null>(null);
  const [asked, setAsked] = React.useState("");
  const [status, setStatus] = React.useState("Loading documents…");
  const [problem, setProblem] = React.useState("");
  const [listProblem, setListProblem] = React.useState("");
  const [round, setRound] = React.useState(0);
  const [busy, setBusy] = React.useState(false);
  const [seconds, setSeconds] = React.useState(0);
  const [preview, setPreview] = React.useState<Preview | null>(null);
  const [sourceBusy, setSourceBusy] = React.useState(false);
  const work = React.useRef<{id: number; controller?: AbortController}>({id: 0});
  const sourceWork = React.useRef<{id: number; controller?: AbortController; url?: string}>({id: 0});
  const engine = catalog?.engines.find(item => item.engine_id === engineId);

  function clearSource() {
    sourceWork.current.controller?.abort();
    if (sourceWork.current.url) URL.revokeObjectURL(sourceWork.current.url);
    sourceWork.current = {id: sourceWork.current.id + 1};
    setPreview(null); setSourceBusy(false);
  }
  function cancel() {
    work.current.controller?.abort();
    work.current = {id: work.current.id + 1};
    setBusy(false);
  }
  function reset() { cancel(); clearSource(); setAnswer(null); setProblem(""); }
  function failed(error: unknown) {
    if (isAuthenticationLoss(error)) onSignedOut();
    if (error instanceof ApiError && error.status === 404) setRound(value => value + 1);
    setStatus(""); setProblem(message(error));
  }

  // Documents can change on the other page, so look again on every return.
  React.useEffect(() => {
    if (!active || signedOut) return;
    const controller = new AbortController();
    api.post<Catalog>("/api/catalog", {}, controller.signal).then(value => {
      const usable = (id: EngineId) => value.engines.some(item => item.engine_id === id && item.implemented && item.available);
      const ready = (id: EngineId) => value.documents.some(document => document.engines[id].ready);
      const first = value.engines.find(item => usable(item.engine_id) && ready(item.engine_id)) ??
        value.engines.find(item => usable(item.engine_id));
      setEngineId(current => usable(current) && ready(current) ? current : first?.engine_id ?? current);
      setSelected(current => current.filter(id => value.documents.some(document => document.document_id === id)));
      if (!catalog) setStatus("Ready");
      setCatalog(value); setListProblem("");
    }).catch(error => {
      if (controller.signal.aborted) return;
      if (isAuthenticationLoss(error)) onSignedOut();
      setListProblem(message(error)); if (!catalog) setStatus("");
    });
    return () => controller.abort();
  }, [active, signedOut, round]);
  // While an answer is on screen, notice when one of its files is deleted or replaced.
  React.useEffect(() => {
    if (!answer || !active || signedOut) return;
    const timer = setInterval(() => { if (!document.hidden) setRound(value => value + 1); }, 20_000);
    return () => clearInterval(timer);
  }, [answer, active, signedOut]);
  // Protected text must not stay on screen once access ends.
  React.useEffect(() => { if (signedOut) reset(); }, [signedOut]);
  React.useEffect(() => () => { work.current.controller?.abort(); sourceWork.current.controller?.abort();
    if (sourceWork.current.url) URL.revokeObjectURL(sourceWork.current.url); }, []);
  React.useEffect(() => {
    if (!busy) return;
    setSeconds(0);
    const timer = setInterval(() => setSeconds(value => value + 1), 1000);
    return () => clearInterval(timer);
  }, [busy]);

  async function ask(event?: React.FormEvent) {
    event?.preventDefault();
    if (!question.trim() || busy || !canAsk || tooLong) return;
    reset();
    const controller = new AbortController();
    const id = work.current.id;
    work.current.controller = controller;
    setBusy(true); setStatus("Finding evidence and preparing an answer…");
    const follow = crypto.randomUUID();
    const timer = setInterval(() => void api.post<{stage: string}>("/api/progress", {follow}, controller.signal)
      .then(({stage}) => { if (id === work.current.id && !settled && stageText(stage)) setStatus(stageText(stage)); })
      .catch(() => undefined), 1000);  // Only the wording is lost.
    let settled = false;
    try {
      const result = await api.post<Answer>("/api/ask", {question, engine_id: engineId, document_ids: selected, use_graph: useGraph, follow}, controller.signal);
      settled = true;
      if (id !== work.current.id || controller.signal.aborted) return;
      if (!["answer", "insufficient_evidence"].includes(result.outcome) || !Array.isArray(result.citations))
        throw new Error("Invalid answer response");
      // The answer is compared with the list of files, so that must not be older than the answer.
      const fresh = await api.post<Catalog>("/api/catalog", {}, controller.signal).catch(() => null);
      if (id !== work.current.id || controller.signal.aborted) return;
      if (fresh) setCatalog(fresh);
      setAnswer(result); setAsked(question); setStatus(result.outcome === "answer" ? "Answered" : "Finished");
    } catch (error) { settled = true; if (!controller.signal.aborted && id === work.current.id) failed(error); }
    finally { clearInterval(timer); if (id === work.current.id) setBusy(false); }
  }

  async function openSource(source: Citation) {
    clearSource();
    const controller = new AbortController();
    const id = sourceWork.current.id;
    sourceWork.current.controller = controller;
    setSourceBusy(true);
    const base = `/documents/${encodeURIComponent(source.document_id)}`, version = `?version_id=${encodeURIComponent(source.version_id)}`;
    const current = () => id === sourceWork.current.id && !controller.signal.aborted;
    try {
      const response = await api.request(`${base}${version}&passage=${encodeURIComponent(source.citation_id)}`, "GET", undefined, controller.signal);
      const text = await response.text();
      if (!current()) return;
      setPreview({source, text, quotes: answer ? quotesFrom(answer, source.citation_id) : []});
      const page = pageOf(source, catalog?.documents ?? []);
      if (page) void picture(`${base}/pages/${page}${version}`, controller.signal, current);
    } catch (error) { if (!controller.signal.aborted && id === sourceWork.current.id) failed(error); }
    finally { if (id === sourceWork.current.id) setSourceBusy(false); }
  }

  async function picture(address: string, signal: AbortSignal, current: () => boolean) {
    try {
      const response = await api.request(address, "GET", undefined, signal);
      if (!response.headers.get("content-type")?.startsWith("image/png")) throw new Error("Invalid page response");
      const blob = await response.blob();
      if (!current()) return;
      const imageUrl = URL.createObjectURL(blob); sourceWork.current.url = imageUrl;
      setPreview(now => now && {...now, imageUrl});
    } catch { if (current()) setPreview(now => now && {...now, imageLost: true}); }  // Its text is there already.
  }

  async function download() {
    if (!preview) return;
    const {source} = preview;
    const controller = sourceWork.current.controller ?? new AbortController();  // Ends when the source is closed.
    const id = sourceWork.current.id;
    try {
      const response = await api.request(`/documents/${encodeURIComponent(source.document_id)}/original?version_id=${encodeURIComponent(source.version_id)}`, "GET", undefined, controller.signal);
      const blob = await response.blob();
      if (id !== sourceWork.current.id || controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href = url; anchor.download = source.display_name;
      anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { if (!controller.signal.aborted && id === sourceWork.current.id) failed(error); }
  }

  const readyCount = catalog?.documents.filter(item => item.engines[engineId].ready).length ?? 0;
  const canAsk = !!engine?.available && readyCount > 0 && (!engine.requires_document || selected.length === 1) && !signedOut;
  const nothing = !!catalog && !catalog.documents.length;
  const longest = catalog?.max_question_chars ?? 2000, tooLong = question.length > longest;
  return <div className="reader-layout" hidden={!active}><nav className="selection-panel" aria-label="Search options">
      <EnginePicker engines={catalog?.engines ?? []} value={engineId} onChange={value => {
        reset(); setEngineId(value); setSelected([]); setStatus("Ready");
      }} />
      <DocumentPicker documents={catalog?.documents ?? null} problem={listProblem} onRetry={() => setRound(round + 1)} engine={engine} filter={filter} onFilter={setFilter} selected={selected} onChange={value => {
        reset(); setSelected(value); setStatus("Ready");
      }} />
    </nav><main className="workspace"><h1 className="visually-hidden">Ask</h1><form id="ask-form" onSubmit={event => void ask(event)}>
      <label htmlFor="question">Question</label><textarea id="question" required value={question} aria-describedby="question-length"
        disabled={signedOut} readOnly={busy} onChange={event => setQuestion(event.target.value)}
        onKeyDown={event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) void ask(event); }}
        placeholder="What would you like to know?" />
      <p id="question-length" className={tooLong ? "hint too-long" : "hint"} role={tooLong ? "alert" : undefined}>{
        tooLong ? `${question.length} of ${longest} characters. Shorten the question to ask it.`
        : question.length > longest * .8 ? `${question.length} of ${longest} characters` : ""}{
        !tooLong && selected.length > 0 && ` Searching only the ${selected.length === 1 ? "file" : `${selected.length} files`} chosen.`}</p>
      {engineId === "graph" && catalog?.connected_facts && <label className="option"><input type="checkbox" checked={useGraph}
        disabled={busy} onChange={event => setUseGraph(event.target.checked)} /> Also follow connected facts</label>}
      <div className="actions"><button type="submit" disabled={!canAsk || busy || tooLong || !question.trim()}>Ask</button>
        {busy && <button type="button" className="secondary" onClick={() => { cancel(); setStatus("Cancelled"); }}>Cancel</button>}
        <button type="button" className="secondary" onClick={() => { reset(); setQuestion(""); setSelected([]); setFilter(""); setStatus("Ready"); }}>Clear</button></div>
    </form>{problem && <Problem text={problem} onRetry={question.trim() && !busy ? () => void ask() : undefined} />}
    <p className="status"><span id="status" role="status">{nothing
        ? "No documents yet. An administrator can add them on the Documents page." : tooLong ? "" : status}</span>
      {busy && <span aria-hidden="true"> {seconds} s</span>}</p>
      <AnswerPanel answer={answer} question={asked} documents={catalog?.documents ?? []} onAgain={question.trim() && !busy ? () => void ask() : undefined} onSource={source => void openSource(source)} />
    </main><SourcePanel preview={preview} documents={catalog?.documents ?? []} loading={sourceBusy} onClose={clearSource} onDownload={() => void download()} /></div>;
}

function App({email, admin, name, logo}: {email: string; admin: boolean; name: string; logo: string}) {
  const [page, setPage] = React.useState<Page>(() => pageAt(location.pathname, admin));
  const [state, setState] = React.useState<"open" | "closing" | "ended">("open");
  const [problem, setProblem] = React.useState("");

  const look = React.useCallback(() => {
    const change = sessionChange(session, csrf());
    if (change === "another") location.reload();  // Shows whoever is signed in now, with their own rights.
    if (change === "ended") setState("ended");  // Clears protected text.
  }, []);
  React.useEffect(() => {
    const timer = setInterval(look, 2000);
    const moved = () => setPage(pageAt(location.pathname, admin));
    window.addEventListener("focus", look); window.addEventListener("popstate", moved);
    return () => { clearInterval(timer); window.removeEventListener("focus", look); window.removeEventListener("popstate", moved); };
  }, []);
  // Somebody who may not see the Admin page is taken to Ask, and so is the address.
  React.useEffect(() => { if (pageAt(location.pathname, true) !== page) history.replaceState(null, "", PAGES[page]); }, []);
  React.useEffect(() => {
    document.title = {ask: "Ask", documents: "Documents", admin: "Admin"}[page] + ` · ${name}`;
  }, [page]);
  const go = (id: Page) => { if (id !== page) history.pushState(null, "", PAGES[id]); setPage(id); };

  async function logout() {
    setState("closing"); setProblem("");  // Clears protected text straight away.
    try { await api.post("/logout", {}); location.replace("/"); }
    catch (error) {
      setState("open");
      setProblem("Signing out could not be confirmed, so you are still signed in. " + message(error)); onError(error);
    }
  }
  const onError = (error: unknown) => {
    if (isAuthenticationLoss(error)) setState("ended");
    if (error instanceof ApiError && error.code === "csrf_denied") look();
  };
  const tab = (id: Page, text: string) => <button type="button" className="tab"
    aria-current={page === id ? "page" : undefined} onClick={() => go(id)}>{text}</button>;
  return <div className="reader-shell"><header className="reader-header"><a className="brand" href="/">{logo && <img className="logo" src={logo} alt="" />}{name}</a>
    {state !== "ended" && <><nav className="tabs" aria-label="Pages">{tab("ask", "Ask")}{tab("documents", "Documents")}
      {admin && tab("admin", "Admin")}</nav>
    <div className="identity"><span>{email}</span>
    <button type="button" className="secondary small" onClick={() => void logout()}>Sign out</button></div></>}</header>
    {problem && <Problem text={problem} />}
    {state === "ended" && <main className="ended"><h1>You are signed out</h1><p>Your session ended, or you signed out in another tab.</p>
      <p><a className="button" href={signInLink(location.pathname)}>Sign in</a></p></main>}
    {state !== "ended" && <AskPage active={page === "ask"} signedOut={state !== "open"}
      onSignedOut={() => setState("ended")} />}
    {page === "documents" && state === "open" && <DocumentsPage api={api} message={message} onError={onError} />}
    {page === "admin" && state === "open" && <AdminPage api={api} message={message} onError={onError} />}
  </div>;
}

const mount = document.getElementById("ragdev-root");
if (mount) createRoot(mount).render(<App email={mount.dataset.email ?? ""} admin={mount.dataset.admin === "yes"}
  name={mount.dataset.name || "RAG Developer Kit"} logo={mount.dataset.logo ?? ""} />);
const resume = document.getElementById("resume");
if (resume) void api.refresh().then(() => {
  const target = new URL(resume.dataset.returnTo ?? "/", location.origin);
  if (target.origin !== location.origin) throw new Error("Invalid return path");
  location.replace(target.pathname + target.search);
}).catch(error => {
  // The session is over: signing in again leads straight back here. Otherwise the service is away for a moment.
  if (isAuthenticationLoss(error)) location.replace(signInLink(resume.dataset.returnTo ?? "/"));
  const status = document.getElementById("status");
  if (status) status.textContent = message(error) + " Reload this page to try again, or sign in.";
});
