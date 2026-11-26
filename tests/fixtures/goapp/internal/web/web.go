// Package web serves the shop over HTTP.
package web

import (
	"net/http"

	shop "example.com/shop/store"
)

var items *shop.Store

func init() {
	http.HandleFunc("/items", addItem)
}

func addItem(w http.ResponseWriter, r *http.Request) {
	// seam: use add-item
	_ = items.Add(r.FormValue("name"))
}

// Serve serves the shop until it stops.
func Serve(s *shop.Store) error {
	items = s
	return http.ListenAndServe(":8080", nil)
}
