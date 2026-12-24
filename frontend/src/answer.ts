import type { Answer, Citation, Quote, SourceDocument, Support } from "./types";

export interface AnswerPart { text: string; support: Support; sources: number[] }

/** The answer's sentences, with each citation as its number in the source list. */
export function answerParts(answer: Answer): AnswerPart[] {
  const numbers = new Map(answer.citations.map((citation, index) => [citation.citation_id, index + 1]));
  return (answer.sentences ?? []).map(sentence => ({
    text: sentence.text,
    // Only an explicit verdict counts. Anything else is shown as not checked.
    support: sentence.support === "supported" || sentence.support === "unsupported" ? sentence.support : "unchecked",
    sources: sentence.citation_ids.flatMap(identifier => numbers.get(identifier) ?? []),
  }));
}

/** The facts that led to a source found through connections, in words, or nothing. */
export function connectionSteps(citation: Citation): string[] {
  return (citation.connections ?? []).map(step =>
    `${step.subject} ${step.relation} ${step.object} (${step.display_name})`);
}

const STAGES: Record<string, string> = {
  search: "Searching your documents…", ranking: "Choosing the best passages…", facts: "Following connected facts…",
  answer: "Writing the answer…", check: "Checking each sentence against its sources…",
};

export const stageText = (stage: string) => STAGES[stage] ?? "";

const REASONS: Record<string, string> = {
  words: "its words", meaning: "its meaning", facts: "connected facts", link: "a link in another document",
  context: "being next to a passage found",
};

/** Why a source was chosen, in words, or nothing. */
export function foundBy(citation: Citation): string {
  const reasons = (citation.found_by ?? []).flatMap(item => REASONS[item] ?? []);
  return reasons.length ? `Found by ${reasons.join(" and ")}` : "";
}

/** A file's name, told apart from others of the same name. */
export const fileName = ({display_name, collection}: Pick<Citation, "display_name" | "collection">) =>
  collection ? `${display_name} in ${collection}` : display_name;

/** A source's title with its file name, or the file name alone. */
export const sourceName = (source: Citation) =>
  source.source_title && source.source_title !== source.display_name ? `${source.source_title} (${fileName(source)})` : fileName(source);

/** The page of a PDF that a source is on, or nothing. */
export function pageOf(source: Citation, documents: SourceDocument[]): number | undefined {
  const pdf = documents.some(item => item.document_id === source.document_id && item.media_type === "application/pdf");
  const page = /^page (\d+)/.exec(source.locator);
  return pdf && page ? Number(page[1]) : undefined;
}

export type Block = {text: string; rows?: undefined} | {rows: string[][]; text?: undefined};

function cells(line: string, framed: boolean): string[] {
  const found = line.split("|").map(cell => cell.trim());
  return framed ? found.slice(1, -1) : found;
}

/** A text in pieces: the tables in it as rows of cells, and what stands between them. */
export function blocks(text: string): Block[] {
  const found: Block[] = [], lines = text.split("\n");
  let plain: string[] = [];
  for (let at = 0; at < lines.length;) {
    let end = at;
    while (end < lines.length && lines[end].includes("|")) end++;
    const framed = lines.slice(at, end).every(line => /^\s*\|.*\|\s*$/.test(line));
    const rows = lines.slice(at, end).map(line => cells(line, framed)).filter(row => !row.every(cell => /^:?-+:?$/.test(cell)));
    if (rows.length > 1 && rows[0].length > 1 && rows.every(row => row.length === rows[0].length)) {
      if (plain.join("").trim()) found.push({text: plain.join("\n")});
      found.push({rows}); plain = [];
    } else plain.push(...lines.slice(at, Math.max(end, at + 1)));
    at = Math.max(end, at + 1);
  }
  if (plain.join("").trim()) found.push({text: plain.join("\n")});
  return found;
}

const rowKey = (row: string[]) => row.filter(Boolean).join("|").replace(/\s+/g, " ");

/** Whether an answer rests on this row of a table. */
export const isQuoted = (row: string[], quotes: Quote[]) =>
  quotes.some(quote => quote.text.includes("|") && rowKey(cells(quote.text, false)) === rowKey(row));

/** The quoted row of a table with the names of its columns, or nothing if the quote is no row. */
export function quotedRow(excerpt: string, quote: Quote): string[][] | undefined {
  for (const {rows} of blocks(excerpt)) {
    const at = rows?.findIndex(row => isQuoted(row, [quote])) ?? -1;
    if (rows && at >= 0) return at ? [rows[0], rows[at]] : [rows[0]];
  }
}

/** The words that the answer's sentences rest on in one source, each once. */
export function quotesFrom(answer: Answer, citationId: string): Quote[] {
  const quotes = (answer.sentences ?? []).flatMap(sentence => sentence.quotes ?? [])
    .filter(quote => quote.citation_id === citationId);
  return quotes.filter((quote, index) => quotes.findIndex(item => item.text === quote.text) === index);
}

/** Where the cited place begins in the text of its document, or -1. */
export const placeAt = (text: string, locator: string) => text.indexOf(`[${locator}]\n`);

/** A text cut into pieces, so that the quoted ones can be marked. Overlapping quotes are marked once. */
export function marked(text: string, quotes: Quote[]): {text: string; quoted: boolean}[] {
  const places = quotes.filter(quote => quote.text.trim()).flatMap(quote => {
    // A quote holds a space where its source has a line break.
    const words = quote.text.trim().split(/\s+/).map(word => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const found = new RegExp(words.join("\\s+")).exec(text);
    return found ? [[found.index, found[0].length] as const] : [];
  }).sort((a, b) => a[0] - b[0]);
  const pieces: {text: string; quoted: boolean}[] = [];
  let at = 0;
  for (const [start, length] of places) {
    if (start < at) continue;
    if (start > at) pieces.push({text: text.slice(at, start), quoted: false});
    pieces.push({text: text.slice(start, start + length), quoted: true});
    at = start + length;
  }
  if (at < text.length) pieces.push({text: text.slice(at), quoted: false});
  return pieces;
}

/** What happened to a source since it was cited: it left the library, or a newer version took its place. */
export function sourceChange(source: Citation, documents: SourceDocument[]): "" | "gone" | "replaced" {
  const now = documents.find(document => document.document_id === source.document_id);
  return !now ? "gone" : now.version_id === source.version_id ? "" : "replaced";
}

/** Which files of an answer changed since, in words, or nothing. */
export function changedSince(answer: Answer, documents: SourceDocument[]): string {
  const names = (kind: "gone" | "replaced") => [...new Set(answer.citations
    .filter(source => sourceChange(source, documents) === kind).map(fileName))];
  const gone = names("gone"), replaced = names("replaced");
  return [gone.length ? `${gone.join(", ")} ${gone.length === 1 ? "is" : "are"} no longer in the library.` : "",
    replaced.length ? `${replaced.join(", ")} ${replaced.length === 1 ? "has" : "have"} a newer version.` : ""].filter(Boolean).join(" ");
}

const plural = (count: number) => `${count} ${count === 1 ? "sentence" : "sentences"}`;

/** One plain line on how far to trust the answer, and whether it deserves a warning. */
export function supportSummary(parts: AnswerPart[]): {text: string; warning: boolean} {
  const count = (support: Support) => parts.filter(part => part.support === support).length;
  const unsupported = count("unsupported"), unchecked = count("unchecked");
  if (!unsupported && !unchecked)
    return {text: parts.length === 1 ? "The sentence is backed by its sources."
      : `All ${plural(parts.length)} are backed by their sources.`, warning: false};
  const found = [[count("supported"), "backed by sources"], [unsupported, "not backed by the cited sources"],
    [unchecked, "not checked"]] as const;
  return {text: found.filter(([number]) => number).map(([number, text], index) =>
    `${index ? number : plural(number)} ${text}`).join(" · ") + ".", warning: true};
}
