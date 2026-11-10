package kylinmask

// conformance_test.go — cross-language byte-identical conformance (K8).
//
// Every case in test/fixtures/cases.json must produce the exact `expected`
// result for its kind (exact string / list / {total,rules} object / "code=N")
// — the contract shared by all KylinMask SDKs. Missing kind = "mask".

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
	"testing"
)

type fixtureCase struct {
	Name    string          `json:"name"`
	Kind    string          `json:"kind"`
	Op      string          `json:"op,omitempty"`
	Config  json.RawMessage `json:"config,omitempty"`
	RawConf string          `json:"config_raw,omitempty"`
	Input   string          `json:"input"`
	Inputs  []string        `json:"inputs,omitempty"`
	Chunks  []string        `json:"chunks,omitempty"`
	// Expected is a per-kind JSON value: string (mask/stream/json/error),
	// []string (batch), {"total": N, "rules": {...}} (stats).
	Expected json.RawMessage `json:"expected"`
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

// rawErrorCode runs the `error` kind against the raw C-ABI (rawabi.go) and
// returns "code=<N>" read from the `err` out-param, mirroring the other
// runners' contract. The Go public API raises without a numeric code.
func rawErrorCode(t *testing.T, c fixtureCase) string {
	t.Helper()
	var config string
	switch c.Op {
	case "create":
		if c.RawConf != "" {
			config = c.RawConf
		} else if c.Config != nil {
			config = string(c.Config)
		}
	case "mask_json":
		// A fresh engine with (or without) the case's structured config.
		if c.Config != nil {
			config = string(c.Config)
		}
	default:
		t.Fatalf("case %s: unknown error op %q", c.Name, c.Op)
	}

	handle, createCode := rawCreate(config)
	if c.Op == "mask_json" {
		if handle == nil {
			t.Fatalf("case %s: engine create failed unexpectedly (code %d)", c.Name, createCode)
		}
		defer rawDestroy(handle)
		errCode := rawMaskJSONCode(handle, c.Input)
		if errCode < 0 {
			t.Fatalf("case %s: the C-ABI did not set the err out-param", c.Name)
		}
		return "code=" + strconv.Itoa(errCode)
	}
	if handle != nil {
		rawDestroy(handle)
		t.Fatalf("case %s: create succeeded unexpectedly", c.Name)
	}
	if createCode < 0 {
		t.Fatalf("case %s: the C-ABI did not set the err out-param", c.Name)
	}
	return "code=" + strconv.Itoa(createCode)
}

func TestFixtureCasesAreByteIdentical(t *testing.T) {
	for _, c := range loadFixtures(t) {
		kind := c.Kind
		if kind == "" {
			kind = "mask"
		}
		var cfg string
		if c.Config != nil {
			cfg = string(c.Config)
		}
		eng, err := New(cfg)
		if err != nil {
			t.Fatalf("case %s: New(%q): %v", c.Name, cfg, err)
		}

		switch kind {
		case "mask":
			got, err := eng.Mask(c.Input)
			eng.Close()
			if err != nil {
				t.Fatalf("case %s: Mask: %v", c.Name, err)
			}
			var want string
			if err := json.Unmarshal(c.Expected, &want); err != nil {
				t.Fatalf("case %s: expected: %v", c.Name, err)
			}
			if got != want {
				t.Errorf("case %s diverged:\n  expected: %q\n  got:      %q", c.Name, want, got)
			}

		case "batch":
			got, err := eng.MaskBatch(c.Inputs)
			eng.Close()
			if err != nil {
				t.Fatalf("case %s: MaskBatch: %v", c.Name, err)
			}
			var want []string
			if err := json.Unmarshal(c.Expected, &want); err != nil {
				t.Fatalf("case %s: expected: %v", c.Name, err)
			}
			if len(got) != len(want) {
				t.Errorf("case %s diverged: want %d results, got %d", c.Name, len(want), len(got))
				continue
			}
			for i := range want {
				if got[i] != want[i] {
					t.Errorf("case %s diverged at [%d]:\n  expected: %q\n  got:      %q", c.Name, i, want[i], got[i])
				}
			}

		case "stream":
			s, err := eng.Stream()
			if err != nil {
				eng.Close()
				t.Fatalf("case %s: Stream: %v", c.Name, err)
			}
			var got bytes.Buffer
			ok := true
			for _, chunk := range c.Chunks {
				out, err := s.Push(chunk)
				if err != nil {
					t.Errorf("case %s: Push: %v", c.Name, err)
					ok = false
					break
				}
				got.WriteString(out)
			}
			if ok {
				fin, err := s.Finish()
				if err != nil {
					t.Errorf("case %s: Finish: %v", c.Name, err)
				} else {
					got.WriteString(fin)
					var want string
					if err := json.Unmarshal(c.Expected, &want); err != nil {
						t.Fatalf("case %s: expected: %v", c.Name, err)
					}
					if got.String() != want {
						t.Errorf("case %s diverged:\n  expected: %q\n  got:      %q", c.Name, want, got.String())
					}
				}
			}
			s.Close()
			eng.Close()

		case "stats":
			for _, text := range c.Inputs {
				if _, err := eng.Mask(text); err != nil {
					eng.Close()
					t.Fatalf("case %s: Mask: %v", c.Name, err)
				}
			}
			st, err := eng.Stats()
			eng.Close()
			if err != nil {
				t.Fatalf("case %s: Stats: %v", c.Name, err)
			}
			var want struct {
				Total uint64            `json:"total"`
				Rules map[string]uint64 `json:"rules"`
			}
			if err := json.Unmarshal(c.Expected, &want); err != nil {
				t.Fatalf("case %s: expected: %v", c.Name, err)
			}
			if st.Total != want.Total {
				t.Errorf("case %s diverged: total want %d, got %d", c.Name, want.Total, st.Total)
			}
			if len(st.Rules) != len(want.Rules) {
				t.Errorf("case %s diverged: rules want %v, got %v", c.Name, want.Rules, st.Rules)
			} else {
				for name, count := range want.Rules {
					if st.Rules[name] != count {
						t.Errorf("case %s diverged: rule %q want %d, got %d", c.Name, name, count, st.Rules[name])
					}
				}
			}

		case "json":
			got, err := eng.MaskJSON(c.Input)
			eng.Close()
			if err != nil {
				t.Fatalf("case %s: MaskJSON: %v", c.Name, err)
			}
			var want string
			if err := json.Unmarshal(c.Expected, &want); err != nil {
				t.Fatalf("case %s: expected: %v", c.Name, err)
			}
			if got != want {
				t.Errorf("case %s diverged:\n  expected: %q\n  got:      %q", c.Name, want, got)
			}

		case "error":
			eng.Close() // the raw path manages its own handle
			var wantStr string
			if err := json.Unmarshal(c.Expected, &wantStr); err != nil {
				t.Fatalf("case %s: expected: %v", c.Name, err)
			}
			got := rawErrorCode(t, c)
			if got != wantStr {
				t.Errorf("case %s diverged:\n  expected: %q\n  got:      %q", c.Name, wantStr, got)
			}

		default:
			eng.Close()
			t.Fatalf("case %s: unknown kind %q", c.Name, kind)
		}
	}
}
