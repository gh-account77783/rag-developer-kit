import assert from "node:assert/strict";
import test from "node:test";
import { ApiError } from "../src/api.ts";
import { placeAt } from "../src/answer.ts";
import { message } from "../src/problems.ts";
import { csrf, pageAt, sessionChange, signInLink } from "../src/session.ts";

test("a tab notices that somebody signed out or in elsewhere", () => {
  assert.equal(csrf("a=1; ragdev_csrf=x%2By; b=2"), "x+y");
  assert.equal(csrf(""), "");
  assert.equal(sessionChange("x", "x"), "same");
  assert.equal(sessionChange("x", ""), "ended");
  assert.equal(sessionChange("x", "y"), "another");
});

test("every page has its own address, and only administrators reach the last", () => {
  assert.deepEqual(["/", "/documents", "/admin", "/other"].map(path => pageAt(path, true)), ["ask", "documents", "admin", "ask"]);
  assert.equal(pageAt("/admin", false), "ask");
  assert.equal(signInLink("/"), "/login");
  assert.equal(signInLink("/documents"), "/login?return_to=%2Fdocuments");
});

test("a failure is said in words that help", () => {
  assert.match(message(new ApiError("invalid_provider_response", "A required service returned an invalid response", 502)), /model/);
  assert.equal(message(new ApiError("new_code", "The server's words", 400)), "The server's words");
  assert.match(message(new TypeError("fetch failed")), /did not answer/);
  assert.match(message(new ApiError("rate_limited", "", 429, 7)), /again in 7 seconds/);
  assert.match(message(new ApiError("rate_limited", "", 429)), /Wait a minute/);
});

test("a source without a quote opens at the place it names", () => {
  assert.equal(placeAt("[page 1]\nOne.\n\n[page 2]\nTwo.", "page 2"), 15);
  assert.equal(placeAt("[page 1]\nOne.", "page 2"), -1);
});
