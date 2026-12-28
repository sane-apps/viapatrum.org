import test from "node:test";
import assert from "node:assert/strict";
import { calcCost, extractJson, ANSWER_MODEL, FAST_MODEL, EMBED_MODEL } from "../src/bedrock.js";
import { PLANS, stripeStatus } from "../src/auth_billing.js";
import { normalizeQuestion } from "../src/ask.js";
import { isAdminRequest } from "../src/moderation.js";

test("Bedrock cost calculation matches US list prices", () => {
  assert.equal(Number(calcCost(ANSWER_MODEL, 1_000_000, 0).toFixed(2)), 0.80);
  assert.equal(Number(calcCost(ANSWER_MODEL, 0, 1_000_000).toFixed(2)), 3.20);
  assert.equal(Number(calcCost(FAST_MODEL, 1_000_000, 1_000_000).toFixed(2)), 0.30);
  assert.equal(Number(calcCost(EMBED_MODEL, 1_000_000, 0).toFixed(2)), 0.10);
});

test("extractJson parses plain and fenced JSON safely", () => {
  assert.deepEqual(extractJson('{"refused":false,"used_indices":[1]}'), { refused: false, used_indices: [1] });
  assert.deepEqual(extractJson('```json\n{"refused":true}\n```'), { refused: true });
  assert.equal(extractJson("not json at all"), null);
});

test("Stripe status enforces TEST MODE only and blocks sk_live_", () => {
  assert.equal(stripeStatus({ STRIPE_ENABLED: "false" }).mode, "stubbed_test_mode");
  assert.equal(stripeStatus({ STRIPE_ENABLED: "true", STRIPE_TEST_SECRET_KEY: "sk_live_12345" }).mode, "blocked_non_test_key");
  assert.equal(stripeStatus({ STRIPE_ENABLED: "true", STRIPE_TEST_SECRET_KEY: "sk_test_12345" }).active, true);
});

test("Plans mirror Anselm tiers ($5, $20, $35, $50 + 10 free)", () => {
  assert.equal(PLANS.free.questions, 10);
  assert.equal(PLANS.reader.priceUsd, 5);
  assert.equal(PLANS.scholar.priceUsd, 20);
  assert.equal(PLANS.patron.priceUsd, 35);
  assert.equal(PLANS.fellow.priceUsd, 50);
});

test("normalizeQuestion collapses whitespace and caps length", () => {
  assert.equal(normalizeQuestion("  What   is   theosis?  "), "What is theosis?");
  assert.equal(normalizeQuestion("a".repeat(500)).length, 400);
});

test("isAdminRequest checks bearer token or admin user flag", () => {
  const req = new Request("https://example.com", { headers: { Authorization: "Bearer secret123" } });
  assert.equal(isAdminRequest(req, { ADMIN_TOKEN: "secret123" }, null), true);
  assert.equal(isAdminRequest(req, { ADMIN_TOKEN: "other" }, null), false);
  assert.equal(isAdminRequest(new Request("https://example.com"), {}, { is_admin: 1 }), true);
});
