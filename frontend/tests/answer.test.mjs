import { test } from "node:test";
import assert from "node:assert/strict";
import { answerParts, changedSince, connectionSteps, foundBy, marked, quotesFrom, sourceName, stageText, supportSummary } from "../src/answer.ts";

const citations = ["x", "y"].map(id => ({citation_id: id}));
const parts = (...sentences) => answerParts({citations, sentences});
const said = (support, ids = ["x"]) => ({text: "Text.", support, citation_ids: ids});

test("citations become their number in the source list; unknown ones are dropped", () => {
  assert.deepEqual(parts(said("supported", ["y", "missing", "x"]))[0].sources, [2, 1]);
  assert.deepEqual(answerParts({citations: []}), []);
});

test("only an explicit verdict is shown as one", () => {
  for (const value of ["unchecked", "", undefined, "SUPPORTED", "maybe"])
    assert.equal(parts(said(value))[0].support, "unchecked");
  assert.equal(parts(said("supported"))[0].support, "supported");
  assert.equal(parts(said("unsupported"))[0].support, "unsupported");
});

test("the summary warns unless every sentence is supported", () => {
  assert.deepEqual(supportSummary(parts(said("supported"), said("supported"))),
    {text: "All 2 sentences are backed by their sources.", warning: false});
  assert.equal(supportSummary(parts(said("supported"))).warning, false);
  assert.deepEqual(supportSummary(parts(said("supported"), said("unsupported"), said("unchecked"))),
    {text: "1 sentence backed by sources · 1 not backed by the cited sources · 1 not checked.", warning: true});
  assert.deepEqual(supportSummary(parts(said("unchecked"))), {text: "1 sentence not checked.", warning: true});
});

test("a source found through connections says which facts led to it", () => {
  const step = {subject: "Ravi", relation: "works on", object: "Payments", display_name: "people.txt"};
  assert.deepEqual(connectionSteps({citation_id: "x", connections: [step]}), ["Ravi works on Payments (people.txt)"]);
  assert.deepEqual(connectionSteps({citation_id: "x"}), []);
});

test("the words an answer rests on are listed once and marked in the source", () => {
  const quote = {citation_id: "x", text: "opens at 06:30", line: 2};
  const answer = {citations, sentences: [{...said("supported"), quotes: [quote, {citation_id: "y", text: "other"}]},
    {...said("supported"), quotes: [quote]}]};
  assert.deepEqual(quotesFrom(answer, "x"), [quote]);
  assert.deepEqual(marked("The gate opens at 06:30 daily.", [quote, {citation_id: "x", text: "at 06:30 daily"},
    {citation_id: "x", text: "absent"}]), [{text: "The gate ", quoted: false}, {text: "opens at 06:30", quoted: true},
    {text: " daily.", quoted: false}]);
  assert.deepEqual(marked("", [quote]), []);
  assert.deepEqual(marked("It opens\n  at 06:30 (daily).", [{citation_id: "x", text: "opens at 06:30 (daily)."}]),
    [{text: "It ", quoted: false}, {text: "opens\n  at 06:30 (daily).", quoted: true}]);
});

test("a source always names its file", () => {
  assert.equal(sourceName({display_name: "fees.pdf", source_title: "Fees 2026"}), "Fees 2026 (fees.pdf)");
  assert.equal(sourceName({display_name: "fees.pdf", source_title: "fees.pdf"}), "fees.pdf");
  assert.equal(sourceName({display_name: "fees.pdf"}), "fees.pdf");
});

test("reasons and stages are words, and unknown ones are left out", () => {
  assert.equal(foundBy({found_by: ["words", "meaning", "new"]}), "Found by its words and its meaning");
  assert.equal(foundBy({}), "");
  assert.match(stageText("check"), /Checking/);
  assert.equal(stageText("new"), "");
});

test("an answer says when its files were deleted or replaced since", () => {
  const cited = (id, version) => ({document_id: id, version_id: version, display_name: `${id}.txt`});
  const answer = {citations: [cited("a", "1"), cited("a", "1"), cited("b", "1"), cited("c", "1")]};
  const now = (...documents) => documents.map(([id, version]) => ({document_id: id, version_id: version}));
  assert.equal(changedSince(answer, now(["a", "1"], ["b", "1"], ["c", "1"])), "");
  assert.equal(changedSince(answer, now(["b", "2"], ["c", "1"])), "a.txt is no longer in the library. b.txt has a newer version.");
});
