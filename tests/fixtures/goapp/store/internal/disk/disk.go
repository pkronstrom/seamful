// Package disk writes the store's files.
package disk

import "os"

// Write writes a file of the store, creating it
// when it is missing. It does not sync.
//go:noinline
func Write(p string) error {
	f, err := os.OpenFile(p, os.O_WRONLY|os.O_CREATE, 0o644)
	if err != nil {
		return err
	}
	return f.Close()
}

// Read reads one.
func Read(p string) (*os.File, error) {
	return os.OpenFile(p, os.O_RDONLY, 0)
}
