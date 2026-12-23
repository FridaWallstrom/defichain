package agent

import (
	"compress/gzip"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type hy4Transport func(*http.Request) (*http.Response, error)

func (f hy4Transport) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func testHY4(t *testing.T) *LLM {
	t.Helper()
	t.Setenv("LLM_BASE_URL", "")
	t.Setenv("LLM_MODEL", "")
	t.Setenv("LLM_COMPACT_AFTER", "4")
	path := filepath.Join(t.TempDir(), "creds.json")
	t.Setenv("HY4_CREDS", path)
	if _, err := NewLLMFromEnv(); err == nil {
		t.Fatal("missing credentials silently accepted")
	}
	if err := os.WriteFile(path, []byte(`{"upstream_host":"example.invalid","headers":[{"name":"Authorization","value":"Bearer first"},{"name":"x-model-id","value":"stale"}]}`), 0600); err != nil {
		t.Fatal(err)
	}
	l, err := NewLLMFromEnv()
	if err != nil {
		t.Fatal(err)
	}
	return l
}

func TestHY4JournalAndWire(t *testing.T) {
	l := testHY4(t)
	if l.Model != "hy4std" || !l.Thinking || l.compactAfter != 4 {
		t.Fatal("wrong Hy4 configuration")
	}
	var previous string
	token := "first"
	l.http.Transport = hy4Transport(func(r *http.Request) (*http.Response, error) {
		if r.URL.String() != "https://copilot.tencent.com/v2/chat/completions" || r.Method != "POST" {
			t.Fatal("wrong endpoint")
		}
		h := r.Header
		if h.Get("Authorization") != "Bearer "+token || h.Get("Content-Encoding") != "gzip" || h.Get("Accept-Encoding") != "identity" || h.Get("X-Model-Id") != "hy4std" {
			t.Fatal("wrong headers")
		}
		rid := h.Get("X-Request-Id")
		if len(rid) != 32 || rid == previous || h.Get("X-Conversation-Request-Id") != rid || h.Get("X-Request-Trace-Id") == "" {
			t.Fatal("invalid request IDs")
		}
		previous = rid
		zr, err := gzip.NewReader(r.Body)
		if err != nil {
			t.Fatal(err)
		}
		defer zr.Close()
		var payload struct {
			Model    string
			Messages []chatMessage
			Stream   bool
			Budget   int `json:"max_completion_tokens"`
		}
		if err := json.NewDecoder(zr).Decode(&payload); err != nil {
			t.Fatal(err)
		}
		if len(payload.Messages) != 2 || payload.Messages[0].Content != summarizeTrades || payload.Model != "hy4std" || !payload.Stream || payload.Budget < 1 || payload.Budget > 64000 {
			t.Fatal("bad request")
		}
		prompt := payload.Messages[1].Content
		if !strings.Contains(prompt, "previous") || !strings.Contains(prompt, "failed") || strings.Contains(prompt, "latest") {
			t.Fatal("wrong history partition")
		}
		raw := `data: {"choices":[{"delta":{"reasoning_content":"ignore this"}}]}
data: {"choices":[{"delta":{"content":"{\"summary\":"}}]}
data: {"choices":[{"delta":{"content":"\"merged\"}"},"finish_reason":"stop"}]}
data: {"usage":{"prompt_tokens":200},"choices":[]}
data: [DONE]
`
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(raw))}, nil
	})
	for _, value := range []string{"first", "rotated"} {
		token = value
		if err := os.WriteFile(l.creds, fmt.Appendf(nil, `{"headers":[{"name":"authorization","value":"Bearer %s"}]}`, token), 0600); err != nil {
			t.Fatal(err)
		}
		m := tradeMemory{summary: "previous", recent: []string{"held", "failed", "bought", "latest"}}
		if !m.compact(context.Background(), l) || m.summary != "merged" || strings.Join(m.recent, ",") != "bought,latest" {
			t.Fatalf("bad compaction: %+v", m)
		}
	}
}

func TestHY4CompactionFailure(t *testing.T) {
	l := testHY4(t)
	l.http.Transport = hy4Transport(func(*http.Request) (*http.Response, error) {
		return &http.Response{StatusCode: 401, Body: http.NoBody}, nil
	})
	m := tradeMemory{summary: "old", recent: []string{"1", "2", "3", "4"}}
	if m.compact(context.Background(), l) || m.summary != "old" || strings.Join(m.recent, ",") != "3,4" {
		t.Fatal("lost recent trades")
	}
}

func TestHY4RejectPartial(t *testing.T) {
	for _, s := range []string{
		`data: {"choices":[{"delta":{"content":"{}"}}]}`,
		"data: [DONE]\n",
		"data: {bad\ndata: [DONE]\n",
		`data: {"error":{"code":14019}}` + "\ndata: [DONE]\n",
		`data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"length"}]}` + "\ndata: [DONE]\n",
	} {
		if _, err := readHY4(strings.NewReader(s)); err == nil {
			t.Errorf("accepted %q", s)
		}
	}
}
