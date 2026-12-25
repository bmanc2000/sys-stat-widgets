-- The database as claude-usage makes it at schema version 3. sys-stat-widgets must make the same one.
PRAGMA user_version = 3;
CREATE TABLE api_status (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      last_attempt TEXT, last_success TEXT, last_error TEXT
    );
CREATE TABLE daily_backfill (
      day TEXT NOT NULL, model TEXT NOT NULL, tokens INTEGER NOT NULL,
      PRIMARY KEY (day, model)
    );
CREATE TABLE ingest_file (
      path TEXT PRIMARY KEY, size INTEGER, mtime REAL, offset INTEGER
    );
CREATE TABLE limit_snapshot (
      id INTEGER PRIMARY KEY,
      captured_at TEXT NOT NULL,
      source TEXT NOT NULL,
      window TEXT NOT NULL,
      used_pct REAL NOT NULL,
      resets_at TEXT
    );
CREATE INDEX limit_snapshot_window_time ON limit_snapshot(window, captured_at);
CREATE TABLE message_usage (
      message_id TEXT NOT NULL,
      request_id TEXT NOT NULL,
      ts TEXT NOT NULL,
      model TEXT NOT NULL,
      project TEXT NOT NULL,
      input_tokens INTEGER, output_tokens INTEGER,
      cache_read_tokens INTEGER, cache_write_tokens INTEGER, cache_write_1h_tokens INTEGER, fast INTEGER,
      PRIMARY KEY (message_id, request_id)
    );
CREATE INDEX message_usage_ts ON message_usage(
      ts, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cache_write_1h_tokens, fast
    );
