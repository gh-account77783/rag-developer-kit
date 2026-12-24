export type EngineId = "graph";
export interface Engine {
  engine_id: EngineId;
  display_name: string;
  implemented: boolean;
  configured: boolean;
  available: boolean;
  max_documents: number;
  requires_document: boolean;
}
export interface SourceDocument {
  document_id: string;
  version_id: string;
  display_name: string;
  media_type: string;
  /** Where it belongs, when another file has the same name. */
  collection?: string;
  engines: Record<EngineId, {state: string; ready: boolean}>;
}
export interface Catalog { engines: Engine[]; documents: SourceDocument[]; connected_facts: boolean; max_question_chars: number }
/** One fact on the way from the question to a source. */
export interface Connection { subject: string; relation: string; object: string; display_name: string }
export interface Citation {
  citation_id: string;
  document_id: string;
  version_id: string;
  display_name: string;
  /** Where it belongs, when another file has the same name. */
  collection?: string;
  locator: string;
  excerpt: string;
  source_title?: string;
  page_number?: number;
  connections?: Connection[];
  /** Why it was chosen: "words", "meaning", "facts", "link" or "context". */
  found_by?: string[];
}
export type Support = "supported" | "unsupported" | "unchecked";
/** The exact words of a source that a sentence rests on. */
export interface Quote { citation_id: string; text: string; line?: number }
export interface Sentence { text: string; citation_ids: string[]; support: Support; quotes?: Quote[] }
export interface Answer {
  outcome: "answer" | "insufficient_evidence";
  answer: string;
  sentences?: Sentence[];
  citations: Citation[];
  verification?: {cached?: boolean};
}
export interface LibraryDocument {
  document_id: string;
  name: string;
  created_at: string;
  status: "processing" | "ready" | "failed";
  error_code: string | null;
  /** A newer upload that is not in use yet. */
  update?: {status: "processing" | "failed"; error_code: string | null} | null;
}
export interface LibraryCollection {
  collection_id: string;
  name: string;
  /** The app it belongs to, when its name is known. */
  app?: string | null;
  shared: boolean;
  documents: LibraryDocument[];
}
export interface Library { can_upload: boolean; collections: LibraryCollection[]; formats: string[] }
/** What the Admin page shows. */
export interface Overview {
  services: {name: string; works: boolean}[];
  models: {use: string; model: string; where: string; last: {code: string; since: string} | null}[];
  files: Record<LibraryDocument["status"], number>;
  failures: {name: string; error_code: string | null}[];
  checks: {on: boolean; configured: boolean};
  facts: {on: boolean; configured: boolean; facts: number; pending: number; done: number; failed: number} | null;
  /** Questions of the last days: each app by its name, and all people together under an empty one. */
  use: {days: number; callers: {app: string; asked: number; unanswered: number; failed: number; remembered: number;
    tokens: number; seconds: number | null}[]};
  people: {
    as_of: string;
    accounts: {email: string; role: "admin" | "reader"; active: boolean}[];
    apps: {name: string; active: boolean}[];
  } | null;
}
