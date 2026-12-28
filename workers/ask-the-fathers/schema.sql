-- Via Patrum: Ask the Church Fathers D1 schema

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  plan TEXT NOT NULL DEFAULT 'free',
  quota_limit INTEGER NOT NULL DEFAULT 10,
  quota_used INTEGER NOT NULL DEFAULT 0,
  period_start INTEGER NOT NULL,
  stripe_customer_id TEXT,
  stripe_subscription_id TEXT,
  is_admin INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS magic_links (
  token_hash TEXT PRIMARY KEY,
  email TEXT NOT NULL,
  expires_at INTEGER NOT NULL,
  used_at INTEGER
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  expires_at INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS fresh_translations (
  chunk_id TEXT PRIMARY KEY,
  lang TEXT NOT NULL,
  author TEXT NOT NULL,
  work TEXT NOT NULL,
  section TEXT NOT NULL,
  migne TEXT,
  corpus TEXT NOT NULL,
  license TEXT NOT NULL,
  original_text TEXT NOT NULL,
  translated_text TEXT NOT NULL,
  verification_note TEXT,
  fidelity_score REAL NOT NULL DEFAULT 0.0,
  verified INTEGER NOT NULL DEFAULT 0,
  model TEXT NOT NULL,
  cost_usd REAL NOT NULL DEFAULT 0.0,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS qa_submissions (
  id TEXT PRIMARY KEY,
  user_id TEXT,
  question TEXT NOT NULL,
  question_norm TEXT NOT NULL,
  answer_md TEXT NOT NULL,
  citations_json TEXT NOT NULL,
  refused INTEGER NOT NULL DEFAULT 0,
  passage_href TEXT,
  passage_key TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  reviewer_note TEXT,
  model TEXT NOT NULL,
  cost_usd REAL NOT NULL DEFAULT 0.0,
  created_at INTEGER NOT NULL,
  reviewed_at INTEGER
);

CREATE INDEX IF NOT EXISTS idx_qa_status ON qa_submissions(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_qa_passage ON qa_submissions(passage_href, status);

CREATE TABLE IF NOT EXISTS bedrock_spend (
  day TEXT PRIMARY KEY,
  calls INTEGER NOT NULL DEFAULT 0,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  embed_tokens INTEGER NOT NULL DEFAULT 0,
  cost_usd REAL NOT NULL DEFAULT 0.0,
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS rate_limits (
  rl_key TEXT PRIMARY KEY,
  window_start INTEGER NOT NULL,
  count INTEGER NOT NULL DEFAULT 0
);
