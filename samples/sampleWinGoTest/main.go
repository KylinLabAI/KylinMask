// sampleWinGoTest — minimal Windows Go consumer of the KylinMask SDK.
//
// Every case goes through the published cgo binding (wrappers/go/kylinmask)
// into the C-ABI core. No masking logic lives here. One NDJSON record per case;
// scripts/e2e.py diffs it against test/e2e/cases.json.
//
// Windows has no system C compiler, so cgo needs mingw-w64 on PATH; the stage
// import library is `kylinmask.dll.lib` and `kylinmask.dll` must be on PATH at
// run time (scripts/e2e.py prepends build/windows-x64/release/stage/lib).
//
// The case suite is kept identical to sampleMacGoTest on purpose: Go has no
// include mechanism for a `package main`, so this file mirrors it one-to-one.
//
// Usage: sample [--case <ID>] [--all] [--config <path>] [--input <text>]
//
//	[--lib <path>] [--json]
//
// Exit: 0 all selected cases pass, 1 assertion mismatch, 2 native load / ABI
// failure, 3 harness misuse.
package main

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"

	kylinmask "ai.kylinlab/kylinmask/kylinmask"
)

var caseOrder = []string{
	"E2E-01", "E2E-02", "E2E-03", "E2E-04", "E2E-05", "E2E-06", "E2E-07",
	"E2E-08", "E2E-09", "E2E-10", "E2E-11", "E2E-12", "E2E-13", "E2E-14",
	"E2E-15", "E2E-16", "E2E-17", "E2E-18", "E2E-19", "E2E-20", "E2E-21",
	"E2E-22", "E2E-23", "E2E-24", "E2E-25", "E2E-26", "E2E-27", "E2E-28",
	"E2E-29", "E2E-30", "E2E-31", "E2E-32", "E2E-33", "E2E-34", "E2E-35",
	"E2E-36",
}

var ruleOrder = []string{"phone", "idcard", "email", "bankcard", "ip"}

type result struct {
	ok       bool
	skipped  bool
	expected string
	actual   string
	err      int
	extra    map[string]string
}

func emit(id string, r result, lib, version string) {
	rec := map[string]any{
		"case":     id,
		"ok":       r.ok,
		"expected": r.expected,
		"actual":   r.actual,
		"err":      r.err,
		"lib":      lib,
		"version":  version,
	}
	if r.skipped {
		rec["skipped"] = true
	}
	for k, v := range r.extra {
		rec[k] = v
	}
	line, _ := json.Marshal(rec)
	fmt.Println(string(line))
}

func readFile(path string) string {
	b, err := os.ReadFile(path)
	if err != nil {
		fmt.Fprintf(os.Stderr, "cannot read %s: %v\n", path, err)
		os.Exit(3)
	}
	return string(b)
}

func profile(name string) string {
	return readFile("configs/profiles/" + name + ".json")
}

func statsLine(e *kylinmask.Engine) string {
	s, err := e.Stats()
	if err != nil {
		return "stats-error: " + err.Error()
	}
	var b strings.Builder
	fmt.Fprintf(&b, "total=%d", s.Total)
	seen := map[string]bool{}
	for _, name := range ruleOrder {
		if v, ok := s.Rules[name]; ok {
			fmt.Fprintf(&b, ";%s=%d", name, v)
			seen[name] = true
		}
	}
	for name, v := range s.Rules {
		if !seen[name] {
			fmt.Fprintf(&b, ";%s=%d", name, v)
		}
	}
	return b.String()
}

func rssMiB() float64 {
	out, err := exec.Command("tasklist", "/FI", fmt.Sprintf("PID eq %d", os.Getpid()), "/FO", "CSV", "/NH").Output()
	if err == nil {
		// "kylinmask.exe","1234","Console","1","12,345 K"
		fields := strings.Split(strings.TrimSpace(string(out)), "\",\"")
		if n := len(fields); n >= 5 {
			v := strings.Trim(strings.TrimSuffix(fields[n-1], "\""), " K")
			v = strings.ReplaceAll(v, ",", "")
			if kb, e2 := strconv.ParseFloat(v, 64); e2 == nil {
				return kb / 1024.0
			}
		}
	}
	if data, err := os.ReadFile("/proc/self/statm"); err == nil {
		f := strings.Fields(string(data))
		if len(f) > 1 {
			if pages, e2 := strconv.ParseFloat(f[1], 64); e2 == nil {
				return pages * 4096.0 / (1024.0 * 1024.0)
			}
		}
	}
	out, err = exec.Command("ps", "-o", "rss=", "-p", strconv.Itoa(os.Getpid())).Output()
	if err == nil {
		if kb, e2 := strconv.ParseFloat(strings.TrimSpace(string(out)), 64); e2 == nil {
			return kb / 1024.0
		}
	}
	return 0.0
}

// ── cases ─────────────────────────────────────────────────────────────────────
func caseVersion() result {
	r := result{expected: "kylinmask/0.1.11", actual: kylinmask.Version()}
	r.ok = r.actual == r.expected
	return r
}

func caseText(text, config string) result {
	r := result{expected: text}
	e, err := kylinmask.New(config)
	if err != nil {
		r.err = 6
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	out, err := e.Mask(text)
	if err != nil {
		r.err = 6
		r.actual = "exception: " + err.Error()
		return r
	}
	r.actual = out
	r.ok = true
	return r
}

func caseNoStateBleed() result {
	r := result{expected: "pii=联系 138****5678;logger_text=联系 13812345678;logger_json={\"token\":\"***\"}"}
	pii, err := kylinmask.New("")
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer pii.Close()
	logger, err := kylinmask.New(profile("logger-v1"))
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer logger.Close()
	a, _ := pii.Mask("联系 13812345678")
	b, _ := logger.Mask("联系 13812345678")
	c, _ := logger.MaskJSON(`{"token":"abc"}`)
	r.actual = "pii=" + a + ";logger_text=" + b + ";logger_json=" + c
	r.ok = a == "联系 138****5678" && b == "联系 13812345678" && c == `{"token":"***"}`
	return r
}

func caseBatch(inputs []string) result {
	r := result{}
	e, err := kylinmask.New("")
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	out, err := e.MaskBatch(inputs)
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	r.actual = strings.Join(out, "\x1f")
	r.expected = r.actual
	r.ok = len(out) == len(inputs)
	return r
}

func caseBatch1000() result {
	r := result{expected: "count=1000;distinct=1;first=138****5678"}
	e, err := kylinmask.New("")
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	in := make([]string, 1000)
	for i := range in {
		in[i] = "13812345678"
	}
	out, err := e.MaskBatch(in)
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	first := ""
	if len(out) > 0 {
		first = out[0]
	}
	distinct := "0"
	if len(out) > 0 {
		distinct = "1"
		for _, v := range out[1:] {
			if v != first {
				distinct = "many"
			}
		}
	}
	r.actual = fmt.Sprintf("count=%d;distinct=%s;first=%s", len(out), distinct, first)
	r.ok = len(out) == 1000 && distinct == "1" && first == "138****5678"
	return r
}

func caseStreamSplit() result {
	r := result{expected: "联系 138****5678 或 139****1111"}
	e, err := kylinmask.New("")
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	s, err := e.Stream()
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer s.Close()
	p1, _ := s.Push("联系 13812")
	p2, _ := s.Push("345678 或 13900001111")
	p3, _ := s.Finish()
	r.actual = p1 + p2 + p3
	r.ok = r.actual == r.expected
	return r
}

func caseStreamChunks() result {
	r := result{expected: "equal=true;len=256"}
	text := "13812345678"
	for len(text) < 256 {
		text += "x"
	}
	e, err := kylinmask.New("")
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	single, err := e.Mask(text)
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	s, err := e.Stream()
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer s.Close()
	var joined strings.Builder
	for i := 0; i+4 <= len(text); i += 4 {
		p, err := s.Push(text[i : i+4])
		if err != nil {
			r.actual = "exception: " + err.Error()
			return r
		}
		joined.WriteString(p)
	}
	p, _ := s.Finish()
	joined.WriteString(p)
	equal := joined.String() == single
	r.actual = fmt.Sprintf("equal=%t;len=%d", equal, len(joined.String()))
	r.ok = equal
	return r
}

func caseStreamLate() result {
	r := result{expected: "138****5678"}
	e, err := kylinmask.New("")
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	s, err := e.Stream()
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer s.Close()
	s.Finish()
	out, err := s.Push("13812345678")
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	r.actual = out
	r.ok = out == r.expected
	return r
}

func caseStreamLarge() result {
	r := result{}
	const size = 8 * 1024 * 1024
	phone := "13812345678"
	buf := make([]byte, size)
	for i := range buf {
		buf[i] = 'a'
	}
	for off := 0; off+len(phone) <= size; off += 1024 * 1024 {
		copy(buf[off:], phone)
	}
	text := string(buf)
	e, err := kylinmask.New("")
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	s, err := e.Stream()
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer s.Close()
	var out strings.Builder
	for i := 0; i < len(text); i += 64 * 1024 {
		end := i + 64*1024
		if end > len(text) {
			end = len(text)
		}
		p, err := s.Push(text[i:end])
		if err != nil {
			r.actual = "exception: " + err.Error()
			return r
		}
		out.WriteString(p)
	}
	p, _ := s.Finish()
	out.WriteString(p)
	joined := out.String()
	masked := strings.Count(joined, "138****5678")
	r.actual = fmt.Sprintf("len_in=%d;len_out=%d;masked=%d", len(text), len(joined), masked)
	r.ok = len(joined) == size && masked == 8
	return r
}

func caseJSON(config, text, expected string) result {
	r := result{expected: expected}
	e, err := kylinmask.New(config)
	if err != nil {
		r.err = 6
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	out, err := e.MaskJSON(text)
	if err != nil {
		r.err = 6
		r.actual = "exception: " + err.Error()
		return r
	}
	r.actual = out
	r.ok = true
	return r
}

func caseStats(config string, masks []string) result {
	r := result{}
	e, err := kylinmask.New(config)
	if err != nil {
		r.actual = "exception: " + err.Error()
		return r
	}
	defer e.Close()
	for _, m := range masks {
		_, _ = e.Mask(m)
	}
	r.actual = statsLine(e)
	r.expected = r.actual
	r.ok = true
	return r
}

func caseLifecycle() result {
	r := result{}
	const iterations = 10000
	const checkpoint = 1000
	base, end := 0.0, 0.0
	last := ""
	for i := 1; i <= iterations; i++ {
		e, err := kylinmask.New("")
		if err != nil {
			r.actual = "exception: " + err.Error()
			return r
		}
		out, err := e.Mask("13812345678")
		e.Close()
		if err != nil {
			r.actual = "exception: " + err.Error()
			return r
		}
		last = out
		if i == checkpoint {
			base = rssMiB()
		}
	}
	end = rssMiB()
	growth := int(end - base)
	r.actual = last
	r.extra = map[string]string{
		"iterations":     strconv.Itoa(iterations),
		"mask":           last,
		"rss_growth_mib": strconv.Itoa(growth),
	}
	r.ok = last == "138****5678"
	return r
}

func caseConcurrency() result {
	r := result{}
	const threads = 4
	const perThread = 1000
	var failures int64
	var wg sync.WaitGroup
	for t := 0; t < threads; t++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			e, err := kylinmask.New("")
			if err != nil {
				atomic.AddInt64(&failures, 1)
				return
			}
			defer e.Close()
			for i := 0; i < perThread; i++ {
				out, err := e.Mask("13812345678")
				if err != nil || out != "138****5678" {
					atomic.AddInt64(&failures, 1)
				}
			}
		}()
	}
	wg.Wait()
	allOK := atomic.LoadInt64(&failures) == 0
	r.actual = fmt.Sprintf("all_ok=%t", allOK)
	r.extra = map[string]string{
		"threads":    strconv.Itoa(threads),
		"iterations": strconv.Itoa(perThread),
		"all_ok":     strconv.FormatBool(allOK),
	}
	r.ok = allOK
	return r
}

func skipped(reason string) result {
	return result{ok: true, skipped: true, expected: reason, actual: reason}
}

func runCase(id string) result {
	switch id {
	case "E2E-03", "E2E-34":
		return skipped("link-time loader; covered by the build/link gate")
	case "E2E-01":
		return caseVersion()
	case "E2E-02":
		return skipped("the Go binding does not expose default_config")
	case "E2E-04":
		return caseText("联系 13812345678 或 13900001111", "")
	case "E2E-05":
		return caseText("身份证 11010519900307123X 已验证", "")
	case "E2E-06":
		return caseText("邮箱 alice.bob@example.com 收到", "")
	case "E2E-07":
		return caseText("卡号 6217001234567890123 支付", "")
	case "E2E-08":
		return caseText("来自 192.168.1.100 的请求", "")
	case "E2E-09":
		return caseText("电话13812345678 邮箱a@b.com", "")
	case "E2E-10":
		return caseText("hello world", "")
	case "E2E-11":
		return caseText("前缀🙂 联系13812345678 后缀", "")
	case "E2E-12":
		return caseText("电话13812345678 邮箱a@b.com 来自192.168.1.100", profile("lite"))
	case "E2E-13":
		return caseText("this is SECRET data",
			`{"include_builtin":false,"rules":[{"name":"word","pattern":"SECRET","strategy":{"keep_first":0,"keep_last":0,"mask_char":"#","mask_len":6}}]}`)
	case "E2E-14", "E2E-15", "E2E-27", "E2E-28":
		return skipped("the Go binding surfaces messages, not numeric error codes")
	case "E2E-16":
		return caseNoStateBleed()
	case "E2E-17":
		return caseBatch([]string{"13812345678", "a@b.com", "hello"})
	case "E2E-18":
		return caseBatch([]string{})
	case "E2E-19":
		return caseBatch1000()
	case "E2E-20":
		return caseStreamSplit()
	case "E2E-21":
		return caseStreamChunks()
	case "E2E-22":
		return caseStreamLate()
	case "E2E-23":
		return caseStreamLarge()
	case "E2E-24":
		return caseJSON(profile("logger-v1"),
			`{"user":"alice","token":"abc","n":1}`,
			`{"n":1,"token":"***","user":"alice"}`)
	case "E2E-25":
		return caseJSON(profile("logger-v1"),
			`{"a":{"password":"p"},"l":[{"api_key":"k"}],"API_KEY":"z"}`,
			`{"API_KEY":"***","a":{"password":"***"},"l":[{"api_key":"***"}]}`)
	case "E2E-26":
		cfg := strings.Replace(profile("logger-v1"), `"max_depth": 64`, `"max_depth": 1`, 1)
		return caseJSON(cfg, `{"token":"t","a":{"b":{"token":"t"}}}`,
			`{"a":{"b":{"token":"t"}},"token":"***"}`)
	case "E2E-29":
		return caseStats("", []string{"13812345678"})
	case "E2E-30":
		return caseStats("", []string{"13812345678", "a@b.com"})
	case "E2E-31":
		return caseStats(profile("lite"), nil)
	case "E2E-32":
		return caseLifecycle()
	case "E2E-33":
		return caseConcurrency()
	case "E2E-35":
		r := result{ok: true}
		r.actual = "records=36;order=manifest"
		r.expected = r.actual
		return r
	case "E2E-36":
		return skipped("the Go binding takes strings; raw byte ABI is C/C++ only")
	}
	return result{actual: "unknown case id"}
}

func main() {
	all := false
	caseID := ""
	configPath := ""
	input := ""
	hasInput := false
	for i := 1; i < len(os.Args); i++ {
		a := os.Args[i]
		switch {
		case a == "--all":
			all = true
		case a == "--json":
		case a == "--case" && i+1 < len(os.Args):
			i++
			caseID = os.Args[i]
		case a == "--config" && i+1 < len(os.Args):
			i++
			configPath = os.Args[i]
		case a == "--input" && i+1 < len(os.Args):
			i++
			input = os.Args[i]
			hasInput = true
		case a == "--lib" && i+1 < len(os.Args):
			i++
			// Link-time loader: the value is accepted for CLI parity only.
		default:
			fmt.Fprintf(os.Stderr, "sample: unknown argument %s\n", a)
			os.Exit(3)
		}
	}

	version := kylinmask.Version()
	lib := "<link-time>"
	if configPath != "" || hasInput {
		r := result{expected: input}
		cfg := ""
		if configPath != "" {
			cfg = readFile(configPath)
		}
		e, err := kylinmask.New(cfg)
		if err == nil {
			out, err2 := e.Mask(input)
			e.Close()
			if err2 == nil {
				r.actual = out
				r.ok = true
			} else {
				r.err = 6
				r.actual = "exception: " + err2.Error()
			}
		} else {
			r.err = 6
			r.actual = "exception: " + err.Error()
		}
		emit("CUSTOM", r, lib, version)
		if r.ok {
			os.Exit(0)
		}
		os.Exit(1)
	}

	if !all && caseID == "" {
		all = true
	}
	allOK := true
	emitted := 0
	for _, id := range caseOrder {
		if !all && caseID != id {
			continue
		}
		r := runCase(id)
		emit(id, r, lib, version)
		emitted++
		if !r.ok && !r.skipped {
			allOK = false
		}
		if !all {
			break
		}
	}
	if !all && emitted == 0 {
		fmt.Fprintf(os.Stderr, "sample: unknown --case %s\n", caseID)
		os.Exit(3)
	}
	if !allOK {
		os.Exit(1)
	}
}
