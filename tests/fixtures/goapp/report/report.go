// Package report writes the weekly report.
package report

import (
	"database/sql"
	"fmt"

	"example.com/shop/store"
	"example.com/shop/store/internal/disk"
)

// Weekly writes the weekly report and marks what it read.
func Weekly(db *sql.DB, items []store.Item) error {
	fmt.Println(len(items))
	/* seam: writes items */
	_, err := db.ExecContext(nil, `UPDATE items SET seen = 1`)
	if err != nil {
		return err
	}
	return disk.Write("report.txt")
}
