CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS assets(id INTEGER PRIMARY KEY, tag TEXT UNIQUE NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL,
  serial TEXT, status TEXT NOT NULL DEFAULT 'In Use', assigned_to TEXT, location TEXT, purchase_date TEXT, warranty_end TEXT);
CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL, requester TEXT NOT NULL,
  category_id INTEGER NOT NULL REFERENCES categories(id), priority TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Open',
  assignee_id INTEGER REFERENCES users(id), asset_id INTEGER REFERENCES assets(id),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, resolved_at TEXT, resolution TEXT);
CREATE TABLE IF NOT EXISTS ticket_events(id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
  note TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS maintenance(id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
  type TEXT NOT NULL, description TEXT NOT NULL, performed_by TEXT NOT NULL, performed_on TEXT NOT NULL, cost REAL DEFAULT 0, next_due TEXT);
CREATE INDEX IF NOT EXISTS ix_t_status ON tickets(status); CREATE INDEX IF NOT EXISTS ix_m_asset ON maintenance(asset_id);
