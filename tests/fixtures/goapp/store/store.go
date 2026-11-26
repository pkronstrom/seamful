// Package store keeps the items.
package store

import (
	"database/sql"
	"os"
)

// Item is one thing for sale.
type Item struct {
	Name  string
	price int
}

// Store keeps the items in a database.
type Store struct {
	Path string
	db   *sql.DB
}

const insert = "INSERT INTO items (name) VALUES (?)"

// Open opens the store at a path.
func Open(path string) (*Store, error) {
	db, err := sql.Open("sqlite", path)
	return &Store{Path: path, db: db}, err
}

// Add keeps one item.
func (s *Store) Add(name string) error {
	_, err := s.db.Exec(insert, name)
	return err
}

func Dump(path string) error {
	return os.WriteFile(path, nil, 0o644)
}

func (s *Store) count() int { return 0 }

// Kind says what an item is.
type Kind int

const (
	KindPen Kind = iota // a pen
	KindInk             // ink
)

// Shelf holds rows.
type Shelf struct {
	Rows []Row
}

// Row is one row of a shelf.
type Row struct{ ID int }

// Stock is what the shop holds.
var Stock = Shelf{Rows: []Row{}}
