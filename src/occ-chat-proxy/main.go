// occ-chat-proxy is the private, chat-only transport for the Breadboard OCC pilot.
package main

import (
	"bytes"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"log"
	"mime"
	"net"
	"net/http"
	"os"
	"regexp"
	"strings"
	"time"
)

const (
	maxInput  = 2 << 20
	maxOutput = 4 << 20
)

var (
	uuid      = regexp.MustCompile("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
	dnsLabel  = regexp.MustCompile("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
	scopedKey = regexp.MustCompile("^[0-9a-f]{64}$")
)

type proxy struct {
	namespace, agent, tenant, revision string
	key, revisionFile                  string
	client                             *http.Client
}

func validID(id, prefix string) bool {
	return strings.HasPrefix(id, prefix) && uuid.MatchString(strings.TrimPrefix(id, prefix))
}

func shortHash(id string) string {
	sum := sha256.Sum256([]byte(id))
	return hex.EncodeToString(sum[:6])
}

func (p proxy) backend(revision string) string {
	service := "chat-" + shortHash(p.agent) + "-rev-" + shortHash(revision)
	return "http://" + service + "." + p.tenant + ".svc.cluster.local:8080/v1/chat/completions"
}

func (p proxy) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost || r.URL.RawQuery != "" || r.URL.ForceQuery ||
		r.URL.EscapedPath() != r.URL.Path {
		http.NotFound(w, r)
		return
	}
	prefix := "/http-chat/namespaces/" + p.namespace + "/agents/" + p.agent + "/revisions/"
	const suffix = "/v1/chat/completions"
	if !strings.HasPrefix(r.URL.Path, prefix) || !strings.HasSuffix(r.URL.Path, suffix) {
		http.NotFound(w, r)
		return
	}
	revision := strings.TrimSuffix(strings.TrimPrefix(r.URL.Path, prefix), suffix)
	pin := p.revision
	if p.revisionFile != "" {
		data, err := os.ReadFile(p.revisionFile)
		if err != nil {
			http.NotFound(w, r)
			return
		}
		pin = strings.TrimSpace(string(data))
	}
	if !validID(revision, "rev_") || revision != pin {
		http.NotFound(w, r)
		return
	}
	keys := r.Header.Values("X-Api-Key")
	if len(keys) != 1 || subtle.ConstantTimeCompare([]byte(keys[0]), []byte(p.key)) != 1 {
		http.Error(w, "Unauthorized", http.StatusUnauthorized)
		return
	}
	kind, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || kind != "application/json" {
		http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
		return
	}
	r.Body = http.MaxBytesReader(w, r.Body, maxInput)
	body, err := io.ReadAll(r.Body)
	if err != nil {
		var tooLarge *http.MaxBytesError
		if errors.As(err, &tooLarge) {
			http.Error(w, "Request too large", http.StatusRequestEntityTooLarge)
		} else {
			http.Error(w, "Invalid request", http.StatusBadRequest)
		}
		return
	}
	var input struct {
		Model    string          `json:"model"`
		User     string          `json:"user,omitempty"`
		Stream   bool            `json:"stream"`
		Messages json.RawMessage `json:"messages"`
	}
	dec := json.NewDecoder(bytes.NewReader(body))
	dec.DisallowUnknownFields()
	if dec.Decode(&input) != nil || dec.Decode(new(any)) != io.EOF ||
		input.Stream || input.Model != "openclaw:main" ||
		len(input.Messages) == 0 || input.Messages[0] != '[' {
		http.Error(w, "Only non-streaming main-agent chat is supported", http.StatusBadRequest)
		return
	}
	// Re-encode validated fields so duplicate JSON keys cannot cross the boundary.
	payload, err := json.Marshal(input)
	if err != nil {
		http.Error(w, "Invalid chat request", http.StatusBadRequest)
		return
	}
	remote, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil || net.ParseIP(remote) == nil {
		http.Error(w, "Unknown peer", http.StatusBadRequest)
		return
	}
	req, err := http.NewRequestWithContext(r.Context(), http.MethodPost, p.backend(revision), bytes.NewReader(payload))
	if err != nil {
		http.Error(w, "Gateway unavailable", http.StatusBadGateway)
		return
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Occ-Identity", "occ-workspace-files")
	req.Header.Set("X-Openclaw-Scopes", "operator.sessions.write")
	req.Header.Set("X-Real-IP", remote)
	res, err := p.client.Do(req)
	if err != nil {
		http.Error(w, "Revision gateway unavailable", http.StatusBadGateway)
		return
	}
	defer res.Body.Close()
	if res.StatusCode >= 300 && res.StatusCode < 400 {
		http.Error(w, "Unexpected gateway redirect", http.StatusBadGateway)
		return
	}
	reply, err := io.ReadAll(io.LimitReader(res.Body, maxOutput+1))
	if err != nil || len(reply) > maxOutput {
		http.Error(w, "Invalid gateway response", http.StatusBadGateway)
		return
	}
	if contentType := res.Header.Get("Content-Type"); contentType != "" {
		w.Header().Set("Content-Type", contentType)
	}
	w.WriteHeader(res.StatusCode)
	_, _ = w.Write(reply)
}

func main() {
	p := proxy{namespace: os.Getenv("OCC_NAMESPACE_ID"), agent: os.Getenv("OCC_AGENT_ID"),
		tenant: os.Getenv("GATEWAY_NAMESPACE"), revision: os.Getenv("OCC_REVISION_ID"),
		revisionFile: os.Getenv("OCC_REVISION_FILE")}
	if !validID(p.namespace, "ns_") || !validID(p.agent, "agt_") ||
		!dnsLabel.MatchString(p.tenant) ||
		((p.revisionFile == "") == (p.revision == "")) ||
		(p.revisionFile == "" && !validID(p.revision, "rev_")) {
		log.Fatal("configure the exact OCC Namespace, Agent, revision, and Kubernetes tenant namespace")
	}
	key, err := os.ReadFile("/etc/occ-chat/key")
	p.key = strings.TrimSpace(string(key))
	if err != nil || !scopedKey.MatchString(p.key) {
		log.Fatal("private chat key must contain 32 bytes encoded as lowercase hex")
	}
	p.client = &http.Client{
		Transport: &http.Transport{DialContext: (&net.Dialer{Timeout: 10 * time.Second}).DialContext},
		Timeout:   10 * time.Minute,
		CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}
	server := &http.Server{
		Addr: ":8443", Handler: p, ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout: 45 * time.Second, WriteTimeout: 11 * time.Minute,
		IdleTimeout: 30 * time.Second,
	}
	log.Fatal(server.ListenAndServeTLS("/etc/occ-chat/tls.crt", "/etc/occ-chat/tls.key"))
}
