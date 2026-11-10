package kylinmask

import (
	"os"
	"path/filepath"
	"testing"
)

func TestMask(t *testing.T) {
	eng, err := New("")
	if err != nil {
		t.Fatal(err)
	}
	defer eng.Close()

	if got := must(eng.Mask("电话 13812345678")); got != "电话 138****5678" {
		t.Fatalf("phone mask = %q", got)
	}
	if got := must(eng.Mask("邮箱 a.b@c.com")); got != "邮箱 a****@c.com" {
		t.Fatalf("email mask = %q", got)
	}

	batch, err := eng.MaskBatch([]string{"13812345678", "13900001111"})
	if err != nil {
		t.Fatal(err)
	}
	if batch[0] != "138****5678" {
		t.Fatalf("batch[0] = %q", batch[0])
	}

	st, err := eng.Stats()
	if err != nil {
		t.Fatal(err)
	}
	if st.Rules["phone"] < 2 {
		t.Fatalf("phone stats = %v", st.Rules)
	}
}

// TestMaskJSON — structured (key-based) masking via the logger-v1 profile.
// Output keys are re-serialized in sorted order: byte-identical to the other
// language SDKs (matches test/integration/python/test_kylinmask.py).
func TestMaskJSON(t *testing.T) {
	profile := filepath.Join("..", "..", "..", "configs", "profiles", "logger-v1.json")
	data, err := os.ReadFile(profile)
	if err != nil {
		t.Fatalf("read logger-v1 profile: %v", err)
	}
	eng, err := New(string(data))
	if err != nil {
		t.Fatal(err)
	}
	defer eng.Close()

	cases := []struct{ in, want string }{
		{`{"token":"abc"}`, `{"token":"***"}`},
		{`{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}`,
			`{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}`},
		{`{"secret":{"inner":"data"},"n":3}`, `{"n":3,"secret":"***"}`},
		{`{"user":{"name":"a","API_KEY":"k"},"list":[{"phone":"1"}],"plain":"x"}`,
			`{"list":[{"phone":"***"}],"plain":"x","user":{"API_KEY":"***","name":"a"}}`},
	}
	for _, c := range cases {
		got, err := eng.MaskJSON(c.in)
		if err != nil {
			t.Fatalf("MaskJSON(%q): %v", c.in, err)
		}
		if got != c.want {
			t.Errorf("MaskJSON(%q) = %q, want %q", c.in, got, c.want)
		}
	}

	// Invalid JSON -> FFI returns NULL -> error.
	for _, bad := range []string{"{not-json}", "{oops"} {
		if _, err := eng.MaskJSON(bad); err == nil {
			t.Errorf("MaskJSON(%q): expected error for invalid JSON", bad)
		}
	}

	// Engine WITHOUT a structured config -> error (never silently echo).
	plain, err := New("")
	if err != nil {
		t.Fatal(err)
	}
	defer plain.Close()
	if _, err := plain.MaskJSON(`{"token":"abc"}`); err == nil {
		t.Error("MaskJSON without structured config must error")
	}
}

func must(s string, err error) string {
	if err != nil {
		panic(err)
	}
	return s
}
