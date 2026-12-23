// Package agent contains the trading agents: scripted bots (arbitrage, liquidation,
// sandwich) and an LLM trader that decides from market observations.
package agent

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"sync/atomic"
	"time"
)

// LLM uses native CodeBuddy Hy4 or an explicitly configured compatible endpoint.
type LLM struct {
	BaseURL string
	APIKey  string
	Model   string
	// Hy4 always reasons at high effort. Optional on compatible endpoints.
	Thinking     bool
	MaxTokens    int
	http         *http.Client
	compactAfter int         // completed rounds, zero for a stateless compatible endpoint
	creds        string      // CodeBuddy header file, only for the native Hy4 transport
	plain        atomic.Bool // send only the standard fields (set after a server rejected the others)
}

// NewLLMFromEnv defaults to direct Hy4. An explicit OpenAI endpoint or
// LLM_MODEL=mock selects the original compatible client instead.
func NewLLMFromEnv() (*LLM, error) {
	l := &LLM{
		BaseURL:  os.Getenv("LLM_BASE_URL"),
		Model:    os.Getenv("LLM_MODEL"),
		APIKey:   os.Getenv("LLM_API_KEY"),
		Thinking: os.Getenv("LLM_THINKING") == "on",
		http:     &http.Client{Timeout: 120 * time.Second},
	}
	if l.BaseURL == "" && l.Model != "mock" {
		if l.Model != "" && l.Model != "hy4" && l.Model != "hy4std" {
			return nil, fmt.Errorf("set LLM_BASE_URL for model %q", l.Model)
		}
		n, err := compactAfter()
		if err != nil {
			return nil, err
		}
		l.compactAfter = n
		if err := l.configureHY4(); err != nil {
			return nil, err
		}
		return l, nil
	}
	if l.BaseURL == "" {
		l.BaseURL = "http://127.0.0.1:28199/v1"
	}
	if l.Model == "" {
		l.Model = "mock"
	}
	l.MaxTokens = 1000
	if l.Thinking {
		l.MaxTokens = 16000
		l.http.Timeout = 10 * time.Minute // thinking can take minutes on a busy server
	}
	if l.APIKey == "" {
		if f := os.Getenv("LLM_API_KEY_FILE"); f != "" {
			b, err := os.ReadFile(f)
			if err != nil {
				return nil, fmt.Errorf("read LLM_API_KEY_FILE: %w", err)
			}
			l.APIKey = strings.TrimSpace(string(b))
		}
	}
	if l.APIKey == "" && !strings.Contains(l.BaseURL, "127.0.0.1") && !strings.Contains(l.BaseURL, "localhost") {
		return nil, fmt.Errorf("set LLM_API_KEY or LLM_API_KEY_FILE for %s", l.BaseURL)
	}
	return l, nil
}

func getenv(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

type chatMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

// ChatJSON sends a system and user prompt and decodes the JSON reply into out. Rate-limit
// and overload errors (429/5xx) are retried with backoff. Only compatible endpoints may
// retry without thinking after exhausting the completion budget.
func (l *LLM) ChatJSON(ctx context.Context, system, user string, out any) (string, error) {
	thinking := l.Thinking
	var lastErr error
	for attempt := 0; attempt < 4; attempt++ {
		if attempt > 0 {
			select {
			case <-ctx.Done():
				return "", ctx.Err()
			case <-time.After(time.Duration(1<<attempt) * time.Second):
			}
		}
		content, finish, status, err := l.chat(ctx, system, user, thinking)
		if err != nil && status == http.StatusBadRequest && l.creds == "" && !l.plain.Load() {
			// Some servers reject the optional fields (JSON mode, chat_template_kwargs).
			l.plain.Store(true)
			lastErr = err
			continue
		}
		switch {
		case err == nil && content == "" && finish == "length" && thinking:
			lastErr = fmt.Errorf("llm: ran out of tokens while thinking; retrying without thinking")
			thinking = false
			continue
		case err == nil && content == "":
			lastErr = fmt.Errorf("llm: empty reply (finish=%s)", finish)
			continue
		case err != nil && (status == http.StatusTooManyRequests || status >= 500):
			lastErr = err
			continue
		case err != nil:
			return "", err
		}
		content = extractJSON(content)
		if !strings.HasPrefix(content, "{") || !json.Valid([]byte(content)) {
			lastErr = fmt.Errorf("llm: expected a JSON object")
			continue
		}
		if err := json.Unmarshal([]byte(content), out); err != nil {
			// A type error can leave out partially populated. Never reuse that plan.
			return "", fmt.Errorf("llm: invalid decision: %w", err)
		}
		return content, nil
	}
	return "", lastErr
}

func (l *LLM) chat(ctx context.Context, system, user string, thinking bool) (content, finish string, status int, err error) {
	if l.creds != "" {
		return l.chatHY4(ctx, system, user)
	}
	req := map[string]any{
		"model":       l.Model,
		"messages":    []chatMessage{{"system", system}, {"user", user}},
		"temperature": 0.3,
		"max_tokens":  l.MaxTokens,
	}
	if !l.plain.Load() {
		req["response_format"] = map[string]string{"type": "json_object"}
	}
	if !thinking && !l.plain.Load() {
		// vLLM passes these to the chat template; different model families read different keys.
		req["chat_template_kwargs"] = map[string]any{"thinking": false, "enable_thinking": false}
	}
	body, _ := json.Marshal(req)
	hreq, err := http.NewRequestWithContext(ctx, http.MethodPost, strings.TrimRight(l.BaseURL, "/")+"/chat/completions", bytes.NewReader(body))
	if err != nil {
		return "", "", 0, err
	}
	hreq.Header.Set("Content-Type", "application/json")
	hreq.Header.Set("Authorization", "Bearer "+l.APIKey)
	resp, err := l.http.Do(hreq)
	if err != nil {
		return "", "", 0, err
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode != http.StatusOK {
		return "", "", resp.StatusCode, fmt.Errorf("llm %d: %.200s", resp.StatusCode, raw)
	}
	var cr struct {
		Choices []struct {
			FinishReason string `json:"finish_reason"`
			Message      struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.Unmarshal(raw, &cr); err != nil || len(cr.Choices) == 0 {
		return "", "", resp.StatusCode, fmt.Errorf("llm: bad response: %.200s", raw)
	}
	return cr.Choices[0].Message.Content, cr.Choices[0].FinishReason, resp.StatusCode, nil
}

// extractJSON drops reasoning (<think>...</think>) and a ```json fence, keeping the object.
func extractJSON(s string) string {
	for {
		i := strings.Index(s, "<think>")
		j := strings.Index(s, "</think>")
		if i < 0 || j < i {
			break
		}
		s = s[:i] + s[j+len("</think>"):]
	}
	s = strings.TrimSpace(s)
	if i := strings.Index(s, "{"); i >= 0 {
		if j := strings.LastIndex(s, "}"); j > i {
			return s[i : j+1]
		}
	}
	return s
}
