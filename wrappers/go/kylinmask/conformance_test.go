package kylinmask

// conformance_test.go — cross-language byte-identical conformance (K8).
//
// Every case in test/fixtures/cases.json must produce byte-identical output
// (exact string equality) — the contract shared by all KylinMask SDKs.

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

type fixtureCase struct {
	Name    string          `json:"name"`
	Config  json.RawMessage `json:"config,omitempty"`
	Input   string          `json:"input"`
	Expected string         `json:"expected"`
}

func loadFixtures(t *testing.T) []fixtureCase {
	t.Helper()
	// go test runs with the package dir as cwd; fixtures live at the repo root.
	data, err := os.ReadFile(filepath.Join("..", "..", "..", "test", "fixtures", "cases.json"))
	if err != nil {
		t.Fatalf("read fixtures: %v", err)
	}
	var doc struct {
		Cases []fixtureCase `json:"cases"`
	}
	if err := json.Unmarshal(data, &doc); err != nil {
		t.Fatalf("parse fixtures: %v", err)
	}
	if len(doc.Cases) == 0 {
		t.Fatal("no fixture cases")
	}
	return doc.Cases
}

func TestFixtureCasesAreByteIdentical(t *testing.T) {
	for _, c := range loadFixtures(t) {
		cfg := string(c.Config)
		eng, err := New(cfg)
		if err != nil {
			t.Fatalf("case %s: New(%q): %v", c.Name, cfg, err)
		}
		got, err := eng.Mask(c.Input)
		eng.Destroy()
		if err != nil {
			t.Fatalf("case %s: Mask: %v", c.Name, err)
		}
		if got != c.Expected {
			t.Errorf("case %s diverged:\n  input:    %q\n  expected: %q\n  got:      %q",
				c.Name, c.Input, c.Expected, got)
		}
	}
}
