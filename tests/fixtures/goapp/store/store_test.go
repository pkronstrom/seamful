package store

import "testing"

func TestAdd(t *testing.T) {
	s, _ := Open(":memory:")
	_ = s.Add("pen")
}
