package agent

import (
	"bufio"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const hy4Base = "https://copilot.tencent.com/v2"

// Pin the origin and refuse redirects. The credential file supplies headers only;
// never let a URL in a capture or a generic LLM override receive the bearer token.
func (l *LLM) configureHY4() error {
	l.Model, l.BaseURL, l.Thinking, l.MaxTokens = "hy4std", hy4Base, true, 16000
	l.APIKey = ""
	l.http.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	l.creds = getenv("HY4_CREDS", os.Getenv("CB_CREDS"))
	if l.creds == "" {
		home, err := os.UserHomeDir()
		if err != nil {
			return fmt.Errorf("set HY4_CREDS: %w", err)
		}
		l.creds = filepath.Join(home, "proxy", "creds.json")
	}
	_, err := l.hy4Headers()
	return err
}

func requestUUID() string {
	var b [16]byte
	rand.Read(b[:])
	b[6] = b[6]&0x0f | 0x40
	b[8] = b[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[:4], b[4:6], b[6:8], b[8:10], b[10:])
}

// Reload on every request so long-running agents pick up a rotated secret.
func (l *LLM) hy4Headers() (http.Header, error) {
	data, err := os.ReadFile(l.creds)
	if err != nil {
		return nil, fmt.Errorf("read HY4_CREDS: %w", err)
	}
	var capture struct {
		Headers []struct{ Name, Value string }
	}
	if json.Unmarshal(data, &capture) != nil {
		return nil, errors.New("invalid HY4_CREDS JSON")
	}
	h := make(http.Header)
	for _, field := range capture.Headers {
		name := strings.ToLower(field.Name)
		if strings.HasPrefix(name, "x-") || name == "authorization" || name == "user-agent" ||
			name == "accept" || name == "accept-language" || name == "sec-fetch-mode" {
			if strings.ContainsAny(field.Value, "\r\n") {
				return nil, errors.New("invalid HY4_CREDS header")
			}
			h.Set(name, field.Value)
		}
	}
	if auth := strings.Fields(h.Get("Authorization")); len(auth) != 2 || !strings.EqualFold(auth[0], "Bearer") {
		return nil, errors.New("HY4_CREDS requires a bearer authorization header")
	}
	return h, nil
}

func (l *LLM) chatHY4(ctx context.Context, system, user string) (string, string, int, error) {
	h, err := l.hy4Headers()
	if err != nil {
		return "", "", 0, err
	}
	var body bytes.Buffer
	zw := gzip.NewWriter(&body)
	err = json.NewEncoder(zw).Encode(map[string]any{
		"model": l.Model, "temperature": 0.3, "stream": true, "reasoning_effort": "high",
		"max_completion_tokens": min(l.MaxTokens, 64000),
		"messages":              []chatMessage{{"system", system}, {"user", user}},
	})
	if err != nil {
		return "", "", 0, err
	}
	if err = zw.Close(); err != nil {
		return "", "", 0, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, hy4Base+"/chat/completions", &body)
	if err != nil {
		return "", "", 0, err
	}
	rid := strings.ReplaceAll(requestUUID(), "-", "")
	now := fmt.Sprint(time.Now().UnixMilli())
	h.Set("Content-Type", "application/json;charset=UTF-8")
	h.Set("Content-Encoding", "gzip")
	h.Set("Accept-Encoding", "identity")
	h.Set("X-Model-Id", l.Model)
	h.Set("X-Request-Id", rid)
	h.Set("X-Conversation-Request-Id", rid)
	h.Set("X-Conversation-Message-Id", strings.ReplaceAll(requestUUID(), "-", ""))
	h.Set("X-Request-Trace-Id", requestUUID())
	h.Set("monitor_httpsendtime", now)
	h.Set("monitor_promptpreparestarttime", now)
	req.Header = h
	resp, err := l.http.Do(req)
	if err != nil {
		return "", "", 502, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return "", "", resp.StatusCode, fmt.Errorf("Hy4 HTTP %d", resp.StatusCode)
	}
	var reader io.Reader = resp.Body
	switch strings.ToLower(resp.Header.Get("Content-Encoding")) {
	case "gzip":
		gz, err := gzip.NewReader(resp.Body)
		if err != nil {
			return "", "", 502, err
		}
		defer gz.Close()
		reader = gz
	case "", "identity":
	default:
		return "", "", 502, errors.New("Hy4: unsupported stream encoding")
	}
	reply, err := readHY4(reader)
	if err != nil {
		return "", "", 200, err
	}
	return reply, "stop", 200, nil
}

// Read only final answer deltas. Reasoning must never be executed as a trade.
func readHY4(r io.Reader) (string, error) {
	scanner := bufio.NewScanner(r)
	scanner.Buffer(nil, 1<<20)
	var content strings.Builder
	for scanner.Scan() {
		data, ok := strings.CutPrefix(scanner.Text(), "data:")
		data = strings.TrimSpace(data)
		if !ok || data == "" {
			continue
		}
		if data == "[DONE]" {
			if strings.TrimSpace(content.String()) == "" {
				return "", errors.New("Hy4: empty completion")
			}
			return content.String(), nil
		}
		var event struct {
			Error   any
			Code    any
			Msg     string
			Choices []struct {
				Delta  struct{ Content string }
				Finish string `json:"finish_reason"`
			}
		}
		if json.Unmarshal([]byte(data), &event) != nil {
			return "", errors.New("Hy4: malformed stream event")
		}
		if event.Error != nil || (event.Msg != "" && event.Code != nil && fmt.Sprint(event.Code) != "0") {
			return "", errors.New("Hy4: upstream stream error")
		}
		if len(event.Choices) == 0 {
			continue
		}
		choice := event.Choices[0]
		if choice.Finish != "" && choice.Finish != "stop" {
			return "", errors.New("Hy4: incomplete or filtered answer")
		}
		content.WriteString(choice.Delta.Content)
		if content.Len() > 1<<20 {
			return "", errors.New("Hy4: oversized completion")
		}
	}
	if err := scanner.Err(); err != nil {
		return "", err
	}
	return "", errors.New("Hy4: stream ended before [DONE]")
}
