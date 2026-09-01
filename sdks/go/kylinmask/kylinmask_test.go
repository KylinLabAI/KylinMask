package kylinmask

import "testing"

func TestMask(t *testing.T) {
	eng, err := New("")
	if err != nil {
		t.Fatal(err)
	}
	defer eng.Destroy()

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

	st, _, err := eng.Stats()
	if err != nil {
		t.Fatal(err)
	}
	if st["phone"] < 2 {
		t.Fatalf("phone stats = %v", st)
	}
}

func must(s string, err error) string {
	if err != nil {
		panic(err)
	}
	return s
}
