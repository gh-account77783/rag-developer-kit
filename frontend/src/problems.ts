import { ApiError } from "./api.ts";

// What a person can do about it, instead of what broke inside.
const WORDS: Record<string, string> = {
  invalid_provider_response: "The model that writes answers sent something unusable. That happens now and then.",
  provider_timeout: "The model took too long to answer. It may be busy.",
  provider_rate_limited: "The model service is limiting requests. Wait a minute.",
  provider_unavailable: "The model service does not answer.",
  provider_authentication_error: "The model service rejected this installation's key. An administrator has to correct it.",
  embedding_unavailable: "The search model does not answer, so nothing can be found right now.",
  query_capacity_exceeded: "Several other questions are being answered. Wait a moment.",
  rate_limited: "You sent many requests in a short time. Wait a minute.",
  retryable_query_error: "A document changed while the answer was being written.",
  identity_unavailable: "The sign-in service does not answer. Nothing is lost.",
  document_not_found: "This file was deleted or replaced, or you may no longer read it.",
  configuration_error: "Something is set up wrongly on the server. An administrator has to correct it.",
};

export function message(error: unknown): string {
  if (!(error instanceof ApiError)) return "The server did not answer. Check your connection.";
  if (error.code === "rate_limited" && error.wait)
    return `You sent many requests in a short time. Try again in ${error.wait} ${error.wait === 1 ? "second" : "seconds"}.`;
  return WORDS[error.code] ?? error.message;
}
