import React from "react";
import { answerParts, blocks, changedSince, connectionSteps, fileName, foundBy, isQuoted, marked, pageOf, placeAt, quotedRow, quotesFrom, sourceChange, sourceName, supportSummary } from "./answer";
import type { Answer, Citation, Engine, EngineId, Quote, SourceDocument } from "./types";

export function EnginePicker({engines, value, onChange}: {
  engines: Engine[]; value: EngineId; onChange: (value: EngineId) => void;
}) {
  if (engines.filter(engine => engine.configured).length < 2) return null;
  return <label>Retrieval method<select value={value} onChange={event => onChange(event.target.value as EngineId)}>
    {engines.map(engine => <option key={engine.engine_id} value={engine.engine_id}
      disabled={!engine.implemented || !engine.available}>
      {engine.display_name}{!engine.configured ? " — not configured" : !engine.available ? " — unavailable" : ""}
    </option>)}
  </select></label>;
}

/** Something failed: said plainly, and with a way to try again. */
export function Problem({text, onRetry}: {text: string; onRetry?: () => void}) {
  return <div className="notice failed problem-box" role="alert"><span>{text}</span>
    {onRetry && <button type="button" className="secondary small" onClick={onRetry}>Try again</button>}</div>;
}

/** On a phone each row becomes a card, with the names of the columns inside. The roles keep it a table for screen readers. */
export function Table({head, rows, names}: {head: string[]; rows: React.ReactNode[][]; names?: string[]}) {
  return <div className="table-scroll"><table role="table" className="list"><thead role="rowgroup"><tr role="row">{head.map((text, column) =>
      <th key={column} role="columnheader">{text || <span className="visually-hidden">Actions</span>}</th>)}</tr></thead>
    <tbody role="rowgroup">{rows.map((row, index) => <tr key={names?.[index] ?? index} role="row">{row.map((cell, column) =>
      <td key={column} role="cell" data-label={column ? head[column] : undefined}>{cell}</td>)}</tr>)}</tbody>
  </table></div>;
}

export function DocumentPicker({documents, engine, selected, onChange, filter, onFilter, problem, onRetry}: {
  documents: SourceDocument[] | null; engine?: Engine; selected: string[]; onChange: (value: string[]) => void;
  filter: string; onFilter: (value: string) => void; problem: string; onRetry: () => void;
}) {
  const [open, setOpen] = React.useState(false);  // Counts on a small screen only, where the list is folded away.
  if (!documents) return <section className="documents" aria-label="Document selection"><h2>Search in</h2>
    {problem ? <Problem text={`The list of documents could not be loaded. ${problem}`} onRetry={onRetry} />
      : <p className="muted">Loading documents…</p>}</section>;
  // The chosen ones limit the search, so they stay in sight whatever the filter says.
  const chosen = documents.filter(document => selected.includes(document.document_id));
  const visible = [...chosen, ...documents.filter(document => !chosen.includes(document)
    && document.display_name.toLocaleLowerCase().includes(filter.toLocaleLowerCase()))];
  const key = engine?.engine_id ?? "graph";
  const ready = documents.filter(document => document.engines[key].ready).length;
  return <section className="documents" aria-label="Document selection">
    <button type="button" className="secondary fold" aria-expanded={open} onClick={() => setOpen(!open)}>
      Search in {selected.length ? `${selected.length} chosen ${selected.length === 1 ? "file" : "files"}` : `all ${ready} ready files`}</button>
    <div className={open ? "" : "folded"}>
    <div className="section-heading"><h2>Search in</h2><span>{ready} ready</span></div>
    <p className="muted">{engine?.requires_document ? "Choose one ready PDF." : selected.length ? `Only the ${selected.length} chosen below (up to 16).` : "All ready documents. Choose some to narrow the search."}</p>
    <input aria-label="Filter documents" type="search" placeholder="Find a document" value={filter}
      onChange={event => onFilter(event.target.value)} />
    <div className="document-list">
      {visible.map(document => <label className="document-row" key={document.document_id}>
        <input type={engine?.max_documents === 1 ? "radio" : "checkbox"} name="documents"
          checked={selected.includes(document.document_id)} disabled={!document.engines[key].ready}
          onChange={event => onChange(engine?.max_documents === 1 ? [document.document_id]
            : event.target.checked ? [...selected, document.document_id].slice(0, 16)
            : selected.filter(identifier => identifier !== document.document_id))} />
        <span>{document.display_name}{document.collection && <small>{document.collection}</small>}{!document.engines[key].ready && <small>{document.engines[key].state.replaceAll("_", " ")}</small>}</span>
      </label>)}
      {visible.length === chosen.length && (filter || !chosen.length) && <p className="muted">{chosen.length ? "No other matching documents." : "No matching documents."}</p>}
    </div>
    {selected.length > 0 && <button type="button" className="secondary" onClick={() => onChange([])}>Clear selection</button>}
    </div>
  </section>;
}

const LABELS = {supported: "Backed by its sources", unsupported: "Not backed by the cited sources", unchecked: "Not checked"};

/** A table from a document. Rows that the answer rests on are marked. */
function Cells({rows, quotes = [], first}: {rows: string[][]; quotes?: Quote[]; first?: React.Ref<HTMLTableRowElement>}) {
  const mine = rows.map((row, index) => index > 0 && isQuoted(row, quotes)), start = mine.indexOf(true);
  return <table className="cells"><thead><tr>{rows[0].map((cell, column) => <th key={column} scope="col">{cell}</th>)}</tr></thead>
    <tbody>{rows.slice(1).map((row, index) => <tr key={index} ref={index + 1 === start ? first : undefined}
      className={mine[index + 1] ? "quoted" : undefined}>{row.map((cell, column) => <td key={column} data-label={rows[0][column]}>{cell}</td>)}</tr>)}</tbody></table>;
}

/** Long ones scroll, so the keyboard must reach them. */
const Passage = ({source, quotes}: {source: Citation; quotes: Quote[]}) =>
  <div className="passage" tabIndex={0} role="region" aria-label={`Passage of ${fileName(source)}, ${source.locator}`}>{
    blocks(source.excerpt).map((block, index) => block.rows ? <Cells key={index} rows={block.rows} quotes={quotes} /> : <p key={index}>{block.text}</p>)}</div>;

function Quoted({source, quote}: {source: Citation; quote: Quote}) {
  const rows = quotedRow(source.excerpt, quote);
  return rows ? <div className="cells-box" tabIndex={0} role="region" aria-label="The row of the table"><Cells rows={rows} quotes={[quote]} /></div>
    : <blockquote>{quote.text}{quote.line && <small>line {quote.line}</small>}</blockquote>;
}

/** The question an answer belongs to. A long one is folded, so that the answer stays in sight. */
const Asked = ({question}: {question: string}) => question.length <= 240 ? <p className="asked">{question}</p>
  : <details className="asked"><summary>{question.slice(0, 160).trimEnd()}… <span>Whole question</span></summary><p>{question}</p></details>;

const REMEMBERED = " From memory: this question was answered before, and its documents have not changed.";

export function AnswerPanel({answer, question, documents, onSource, onAgain}: {
  answer: Answer | null; question: string; documents: SourceDocument[]; onSource: (source: Citation) => void; onAgain?: () => void;
}) {
  if (!answer) return <section className="empty-state"><h2>Ask your documents</h2>
    <p>Every answer shows its sources, and says which sentences were checked against them.</p></section>;
  if (answer.outcome !== "answer") return <section className="answer-panel" aria-label="Answer">
    <h2>No supported answer</h2><Asked question={question} /><p>Nothing in the documents searched answers this question.</p>
    <p className="muted">Name what you mean more exactly, clear the choice of files, or look on the Documents page whether the file is there and ready.
      {answer.verification?.cached && REMEMBERED}</p></section>;
  const parts = answerParts(answer);
  const summary = supportSummary(parts);
  const remembered = answer.verification?.cached, changed = changedSince(answer, documents);
  const opener = (number: number) => <button key={number} type="button" className="cite"
    aria-label={`Open source ${number}`} onClick={() => onSource(answer.citations[number - 1])}>{number}</button>;
  return <section className="answer-panel" aria-label="Answer"><h2>Answer</h2><Asked question={question} />
    {changed && <div className="notice outdated problem-box" role="alert"><span>This answer is out of date. {changed}</span>
      {onAgain && <button type="button" className="secondary small" onClick={onAgain}>Ask again</button>}</div>}
    <div className="answer-text">{parts.length ? parts.map((part, index) => <React.Fragment key={index}>
      <span className={`sentence ${part.support}`} title={LABELS[part.support]}>{part.text}{part.support !== "supported" &&
        <span className="visually-hidden"> ({LABELS[part.support]})</span>}</span>{part.sources.map(opener)}{" "}
    </React.Fragment>) : answer.answer}</div>
    {parts.length > 0 && <p className={summary.warning ? "check warning" : "check"}>{summary.text}{remembered && !changed && REMEMBERED}</p>}
    {!!answer.citations.length && <><h3>Sources</h3><ol className="citations">{answer.citations.map(source => {
      const steps = connectionSteps(source), quotes = quotesFrom(answer, source.citation_id);
      return <li key={source.citation_id}><button type="button" className="source-link" onClick={() => onSource(source)}>
        {sourceName(source)} · {source.locator}</button>
        {steps.length > 0 && <p className="chain">Found through connections: {steps.join(" → ")}</p>}
        {!steps.length && foundBy(source) && <p className="chain">{foundBy(source)}</p>}
        {quotes.map(quote => <Quoted key={quote.text} source={source} quote={quote} />)}
        {!quotes.length ? <Passage source={source} quotes={quotes} />
          : <details><summary>Whole passage</summary><Passage source={source} quotes={quotes} /></details>}</li>;
    })}</ol></>}
  </section>;
}

/** The document's text, scrolled to the words the answer rests on, or else to the place it names. */
function SourceText({text, quotes, locator}: {text: string; quotes: Quote[]; locator: string}) {
  const first = React.useRef<HTMLElement>(null);
  React.useEffect(() => {
    // Moves the text inside its own box. The page itself moves only if the box is out of sight, as on a phone.
    const box = first.current?.closest<HTMLElement>(".source-text");
    if (first.current && box) box.scrollTop += first.current.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight / 3;
    box?.closest("aside")?.scrollIntoView({block: "nearest"});
  }, [text]);
  const pieces = blocks(text).map(block => block.rows ? block : {pieces: marked(block.text, quotes)});
  const start = pieces.findIndex(block => "rows" in block ? block.rows.some(row => isQuoted(row, quotes)) : block.pieces.some(piece => piece.quoted));
  const lost = start < 0 && placeAt(text, locator) >= 0;
  return <>{lost && <p className="hint">No single line could be named. The answer rests on the part that begins at {locator}.</p>}
    <div className="source-text" tabIndex={0} role="region" aria-label="Text of the source">{pieces.map((block, index) => {
      if ("rows" in block) return <Cells key={index} rows={block.rows} quotes={quotes} first={index === start ? first as React.Ref<HTMLTableRowElement> : undefined} />;
      const quoted = block.pieces.findIndex(piece => piece.quoted), whole = block.pieces.map(piece => piece.text).join("");
      const place = lost ? placeAt(`${whole}\n`, locator) : -1;
      if (place >= 0) return <p key={index}>{whole.slice(0, place)}<strong ref={first}>{`[${locator}]`}</strong>{whole.slice(place + locator.length + 2)}</p>;
      return <p key={index}>{block.pieces.map((piece, number) => piece.quoted
        ? <mark key={number} ref={index === start && number === quoted ? first : undefined}>{piece.text}</mark> : piece.text)}</p>;
    })}</div></>;
}

export interface Preview {source: Citation; text: string; quotes: Quote[]; /** Of the PDF page, once it is there. */ imageUrl?: string; imageLost?: boolean}
export function SourcePanel({preview, documents, loading, onClose, onDownload}: {
  preview: Preview | null; documents: SourceDocument[]; loading: boolean; onClose: () => void; onDownload: () => void;
}) {
  const heading = React.useRef<HTMLHeadingElement>(null);
  const open = !!preview || loading;
  const opener = React.useRef<Element | null>(null);
  // Focus moves into the source that opens, and back to what opened it when the panel closes.
  React.useEffect(() => {
    if (loading) {
      opener.current = document.activeElement;
      heading.current?.focus({preventScroll: true});
    } else if (!open && opener.current instanceof HTMLElement) {
      opener.current.focus({preventScroll: true});
      opener.current.scrollIntoView({block: "nearest"});  // On a phone the source stands below the answer.
      opener.current = null;
    }
  }, [open, loading]);
  if (!open) return null;
  const change = preview && sourceChange(preview.source, documents), page = preview && pageOf(preview.source, documents);
  return <aside className="source-panel" aria-label="Source preview" onKeyDown={event => { if (event.key === "Escape") onClose(); }}>
    <div className="section-heading"><h2 ref={heading} tabIndex={-1}>Source</h2>
    <button type="button" className="secondary" onClick={onClose}>Close</button></div>
    {loading ? <p role="status">Loading source…</p> : preview && <>
      <h3>{fileName(preview.source)}</h3><p className="muted">{preview.source.locator}</p>
      {change && <p className="notice outdated" role="alert">{change === "gone" ? "This file is no longer in the library."
        : "This file has a newer version. Below is the one the answer used."}</p>}
      <SourceText text={preview.text} quotes={preview.quotes} locator={preview.source.locator} />
      {!!page && change !== "gone" && <figure><figcaption>Page {page} as it looks</figcaption>
        {preview.imageUrl ? <a href={preview.imageUrl} target="_blank" rel="noopener"><img src={preview.imageUrl}
            alt={`Page ${page} of ${preview.source.display_name}. Opens larger in a new tab.`} /></a>
          : <p className="muted" role="status">{preview.imageLost ? "The picture of this page could not be made." : "Loading the page…"}</p>}</figure>}
      {change !== "gone" && <button type="button" onClick={onDownload}>Download original</button>}
    </>}
  </aside>;
}
