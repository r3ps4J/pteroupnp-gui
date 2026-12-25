package store

import (
	"database/sql"
	"os"
	"path/filepath"
	"time"

	_ "modernc.org/sqlite"
)

type Key struct {
	Port  int    `json:"port"`
	Proto string `json:"proto"`
}

type Mapping struct {
	Port      int
	Proto     string
	Label     string
	CreatedAt string
}

type Store struct {
	db *sql.DB
}

func Open(dbPath string) (*Store, error) {
	if dir := filepath.Dir(dbPath); dir != "" && dir != "." {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return nil, err
		}
	}
	db, err := sql.Open("sqlite", dbPath)
	if err != nil {
		return nil, err
	}
	_, err = db.Exec(`
		CREATE TABLE IF NOT EXISTS mappings (
			port INTEGER NOT NULL,
			proto TEXT NOT NULL,
			label TEXT NOT NULL,
			created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
			PRIMARY KEY (port, proto)
		)
	`)
	if err != nil {
		_ = db.Close()
		return nil, err
	}
	return &Store{db: db}, nil
}

func (s *Store) Close() error {
	return s.db.Close()
}

func (s *Store) List() (map[Key]Mapping, error) {
	rows, err := s.db.Query("SELECT port, proto, label, created_at FROM mappings")
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	out := make(map[Key]Mapping)
	for rows.Next() {
		var m Mapping
		if err := rows.Scan(&m.Port, &m.Proto, &m.Label, &m.CreatedAt); err != nil {
			return nil, err
		}
		out[Key{Port: m.Port, Proto: m.Proto}] = m
	}
	return out, rows.Err()
}

func (s *Store) Add(port int, proto, label string) error {
	_, err := s.db.Exec(
		`INSERT INTO mappings (port, proto, label) VALUES (?, ?, ?)
		 ON CONFLICT(port, proto) DO UPDATE SET label = excluded.label`,
		port, proto, label,
	)
	return err
}

func (s *Store) Delete(port int, proto string) error {
	_, err := s.db.Exec("DELETE FROM mappings WHERE port = ? AND proto = ?", port, proto)
	return err
}

// FormatRFC3339 converts SQLite's UTC CURRENT_TIMESTAMP ("2006-01-02 15:04:05") to RFC3339 Z.
func FormatRFC3339(ts string) string {
	if ts == "" {
		return ""
	}
	if t, err := time.Parse("2006-01-02 15:04:05", ts); err == nil {
		return t.UTC().Format(time.RFC3339)
	}
	return ts
}
