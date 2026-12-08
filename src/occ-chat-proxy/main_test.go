package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type roundTripper func(*http.Request) (*http.Response, error)

func (f roundTripper) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func fixture(fn roundTripper) proxy {
	return proxy{
		namespace: "ns_40514dcf-071b-4f3b-9e8f-c8eec1e60944",
		agent:     "agt_6a239492-5880-4634-9824-3f9db938c43c",
		tenant:    "oce-5a5c69cac4262c2", revision: revision, key: strings.Repeat("a", 64),
		client: &http.Client{Transport: fn, CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
			return http.ErrUseLastResponse
		}},
	}
}

const (
	revision = "rev_e92d9dac-5f43-4121-87fa-e54bfbf085d5"
	valid    = `{"model":"openclaw:main","messages":[{"role":"user","content":"nonce"}],"stream":false}`
)

func request(p proxy, method, suffix, body string) *http.Request {
	path := "/http-chat/namespaces/" + p.namespace + "/agents/" + p.agent + "/revisions/" + revision + suffix
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	r.Header.Set("X-Api-Key", p.key)
	r.Header.Set("Content-Type", "application/json")
	return r
}

func TestExactChatAndHeaderBoundary(t *testing.T) {
	calls := 0
	p := fixture(func(r *http.Request) (*http.Response, error) {
		calls++
		if got := r.URL.String(); got != "http://chat-53cf663c870d-rev-e87ff54b430a.oce-5a5c69cac4262c2.svc.cluster.local:8080/v1/chat/completions" {
			t.Fatalf("unexpected target %s", got)
		}
		for _, h := range []string{"Cookie", "Authorization", "X-Api-Key", "X-Forwarded-For", "X-Occ-Browser-Key"} {
			if r.Header.Get(h) != "" {
				t.Fatalf("forwarded %s", h)
			}
		}
		if r.Header.Get("X-Occ-Identity") != "occ-workspace-files" ||
			r.Header.Get("X-Openclaw-Scopes") != "operator.sessions.write" ||
			r.Header.Get("X-Real-IP") != "192.0.2.1" {
			t.Fatal("bad generated credentials or peer address")
		}
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader("nonce"))}, nil
	})
	r := request(p, "POST", "/v1/chat/completions", valid)
	for _, h := range []string{"Cookie", "Authorization", "X-Forwarded-For", "X-Occ-Browser-Key", "X-Occ-Identity", "X-Openclaw-Scopes", "X-Real-IP"} {
		r.Header.Set(h, "untrusted")
	}
	w := httptest.NewRecorder()
	p.ServeHTTP(w, r)
	if w.Code != 200 || w.Body.String() != "nonce" || calls != 1 {
		t.Fatalf("unexpected response %d, calls %d", w.Code, calls)
	}
}

func TestRejectionsNeverContactGateway(t *testing.T) {
	p := fixture(func(_ *http.Request) (*http.Response, error) {
		t.Fatal("rejected request reached gateway")
		return nil, nil
	})
	for _, tt := range []struct {
		name, method, path, body string
		alter                    func(*http.Request)
		code                     int
	}{
		{"wrong key", "POST", "/v1/chat/completions", valid, func(r *http.Request) { r.Header.Set("X-Api-Key", "bad") }, 401},
		{"duplicate key", "POST", "/v1/chat/completions", valid, func(r *http.Request) { r.Header.Add("X-Api-Key", p.key) }, 401},
		{"other agent", "POST", "/v1/chat/completions", valid, func(r *http.Request) { r.URL.Path = strings.Replace(r.URL.Path, p.agent, "other", 1) }, 404},
		{"stale revision", "POST", "/v1/chat/completions", valid, func(r *http.Request) {
			r.URL.Path = strings.Replace(r.URL.Path, revision, "rev_544f5581-f06d-4f93-b37b-aa454ebb9310", 1)
		}, 404},
		{"admin route", "POST", "/tools/invoke", valid, nil, 404},
		{"wrong method", "GET", "/v1/chat/completions", valid, nil, 404},
		{"encoded slash", "POST", "/v1%2fchat/completions", valid, nil, 404},
		{"query", "POST", "/v1/chat/completions?target=elsewhere", valid, nil, 404},
		{"stream", "POST", "/v1/chat/completions", strings.Replace(valid, "false", "true", 1), nil, 400},
		{"oversize", "POST", "/v1/chat/completions", strings.Repeat("x", maxInput+1), nil, 413},
	} {
		t.Run(tt.name, func(t *testing.T) {
			r := request(p, tt.method, tt.path, tt.body)
			if tt.alter != nil {
				tt.alter(r)
			}
			w := httptest.NewRecorder()
			p.ServeHTTP(w, r)
			if w.Code != tt.code {
				t.Errorf("got %d want %d", w.Code, tt.code)
			}
		})
	}
}

func TestMissingRevisionIsNotRetriedOrRedirected(t *testing.T) {
	for _, status := range []int{302, 503} {
		calls := 0
		p := fixture(func(r *http.Request) (*http.Response, error) {
			calls++
			if !strings.Contains(r.URL.Host, "-rev-e87ff54b430a.") {
				t.Fatal("request fell back to another backend")
			}
			return &http.Response{StatusCode: status, Header: http.Header{"Location": {"https://elsewhere.invalid/"}},
				Body: io.NopCloser(strings.NewReader("unavailable"))}, nil
		})
		w := httptest.NewRecorder()
		p.ServeHTTP(w, request(p, "POST", "/v1/chat/completions", valid))
		if calls != 1 || w.Code < 500 || w.Header().Get("Location") != "" {
			t.Fatalf("unexpected result: HTTP %d, calls %d", w.Code, calls)
		}
	}
}

func TestHTTPSClientRequiresTrust(t *testing.T) {
	p := fixture(func(_ *http.Request) (*http.Response, error) {
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader("nonce"))}, nil
	})
	server := httptest.NewTLSServer(p)
	defer server.Close()
	path := request(p, "POST", "/v1/chat/completions", valid).URL.Path
	send := func(client *http.Client) (*http.Response, error) {
		r, err := http.NewRequest("POST", server.URL+path, strings.NewReader(valid))
		if err != nil {
			return nil, err
		}
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("X-Api-Key", p.key)
		return client.Do(r)
	}
	if response, err := send(http.DefaultClient); err == nil {
		response.Body.Close()
		t.Fatal("an untrusted TLS certificate was accepted")
	}
	response, err := send(server.Client())
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	reply, err := io.ReadAll(response.Body)
	if err != nil || response.StatusCode != 200 || string(reply) != "nonce" {
		t.Fatalf("verified HTTPS request failed: %d", response.StatusCode)
	}
}
