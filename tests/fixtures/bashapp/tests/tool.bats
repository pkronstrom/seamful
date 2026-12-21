@test "sends a note" {
  run "$BATS_TEST_DIRNAME/../tool" send echo hi
  [ "$status" -eq 0 ]
}
