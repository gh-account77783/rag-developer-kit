import assert from "node:assert/strict";
import test from "node:test";
import { blocks, fileName, isQuoted, pageOf, quotedRow, sourceName } from "../src/answer.ts";

const page = "Departures\n\nRoute | Time | Slots\nJuniper | 09:45 | 6\nCedar |  | 2\n\nAsk at the desk.";
const row = {citation_id: "x", text: "Juniper | 09:45 | 6"};

test("tables in a text are found with their empty cells, and the rest stays text", () => {
  assert.deepEqual(blocks(page), [{text: "Departures\n"}, {rows: [["Route", "Time", "Slots"], ["Juniper", "09:45", "6"], ["Cedar", "", "2"]]},
    {text: "\nAsk at the desk."}]);
  assert.deepEqual(blocks("| A | B |\n|---|:-:|\n| 1 | 2 |"), [{rows: [["A", "B"], ["1", "2"]]}]);
  for (const text of ["Fees: a | b", "a | b\nc | d | e", "No table", "x || y\nplain"]) assert.deepEqual(blocks(text), [{text}]);
  assert.deepEqual(blocks(""), []);
});

test("the row an answer rests on is shown under the names of its columns", () => {
  assert.deepEqual(quotedRow(page, row), [["Route", "Time", "Slots"], ["Juniper", "09:45", "6"]]);
  assert.deepEqual(quotedRow(page, {...row, text: "Cedar | | 2"}), [["Route", "Time", "Slots"], ["Cedar", "", "2"]]);
  assert.equal(quotedRow(page, {...row, text: "Ask at the desk."}), undefined);
  assert.equal(isQuoted(["Juniper", "09:45", "7"], [row]), false);
});

test("a file is told apart from another of the same name", () => {
  assert.equal(fileName({display_name: "harbour.txt", collection: "port"}), "harbour.txt in port");
  assert.equal(sourceName({display_name: "harbour.txt", collection: "port", source_title: "Harbour"}), "Harbour (harbour.txt in port)");
  assert.equal(sourceName({display_name: "harbour.txt"}), "harbour.txt");
});

test("only a PDF has a page to look at", () => {
  const files = [{document_id: "d", media_type: "application/pdf"}, {document_id: "t", media_type: "text/html"}];
  assert.equal(pageOf({document_id: "d", locator: "page 12, part 2"}, files), 12);
  assert.equal(pageOf({document_id: "t", locator: "page 1"}, files), undefined);
  assert.equal(pageOf({document_id: "d", locator: "line 1"}, files), undefined);
});
