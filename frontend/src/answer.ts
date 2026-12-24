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

/** A source's title with its file name, or the file name alone. */
export const sourceName = ({source_title, display_name}: Citation) =>
  source_title && source_title !== display_name ? `${source_title} (${display_name})` : display_name;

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
    .filter(source => sourceChange(source, documents) === kind).map(source => source.display_name))];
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
