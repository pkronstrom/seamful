// Package cli is the shop command.
package cli

import (
	"fmt"
	"os"

	"github.com/spf13/cobra"

	"example.com/shop/internal/web"
	"example.com/shop/store"
)

var listCmd = &cobra.Command{Use: "list", Run: list}

func list(cmd *cobra.Command, args []string) {
	fmt.Fprintln(os.Stdout, "items")
}

// Execute runs the shop command.
func Execute() {
	root := &cobra.Command{
		Use: "shop",
		RunE: func(cmd *cobra.Command, args []string) error {
			s, err := store.Open("shop.db")
			if err != nil {
				return err
			}
			return web.Serve(s)
		},
	}
	root.AddCommand(listCmd)
	_ = root.Execute()
}
