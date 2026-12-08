// Private workspace file service for one pinned Breadboard agent.
package main

import (
	"bytes"
	"crypto/rand"
	"crypto/subtle"
	"errors"
	"io"
	"log"
	"net/http"
	"os"
	"regexp"
	"strings"
	"syscall"
	"time"
	"unicode/utf8"
)

const limit = 16 * 1024

var (
	id         = regexp.MustCompile("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
	keyPattern = regexp.MustCompile("^[a-f0-9]{64}$")
)

type files struct {
	root        *os.Root
	key, prefix string
}

func allowed(name string) bool {
	switch name {
	case "AGENTS.md", "SOUL.md", "IDENTITY.md", "USER.md":
		return true
	}
	return false
}

func validText(b []byte) bool {
	return len(b) <= limit && utf8.Valid(b) && !bytes.ContainsRune(b, 0)
}

func regular(info os.FileInfo) bool {
	st, ok := info.Sys().(*syscall.Stat_t)
	return info.Mode().IsRegular() && ok && st.Nlink == 1
}

func (f files) read(name string) ([]byte, error) {
	file, err := f.root.OpenFile(name, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !regular(info) {
		return nil, errors.New("not a unique regular workspace file")
	}
	b, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil || !validText(b) {
		return nil, errors.New("invalid workspace content")
	}
	return b, nil
}

func (f files) write(name string, b []byte) error {
	info, err := f.root.Lstat(name)
	if (err == nil && !regular(info)) || (err != nil && !errors.Is(err, os.ErrNotExist)) {
		return errors.New("not a unique regular workspace file")
	}
	tmp := ".occ-file-" + rand.Text()
	file, err := f.root.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	defer f.root.Remove(tmp)
	_, writeErr := file.Write(b)
	syncErr := file.Sync()
	closeErr := file.Close()
	if err := errors.Join(writeErr, syncErr, closeErr); err != nil {
		return err
	}
	// Atomic replacement does not follow a link placed at the target.
	return f.root.Rename(tmp, name)
}

func (f files) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	name, matched := strings.CutPrefix(r.URL.Path, f.prefix)
	if !matched || !allowed(name) || r.URL.EscapedPath() != r.URL.Path || r.URL.RawQuery != "" || r.URL.ForceQuery {
		http.NotFound(w, r)
		return
	}
	keys := r.Header.Values("X-Api-Key")
	if len(keys) != 1 || subtle.ConstantTimeCompare([]byte(keys[0]), []byte(f.key)) != 1 {
		http.Error(w, "Unauthorized", http.StatusUnauthorized)
		return
	}
	switch r.Method {
	case http.MethodGet:
		b, err := f.read(name)
		if errors.Is(err, os.ErrNotExist) {
			http.NotFound(w, r)
		} else if err != nil {
			http.Error(w, "Unavailable", http.StatusServiceUnavailable)
		} else {
			w.Header().Set("Content-Type", "text/plain; charset=utf-8")
			_, _ = w.Write(b)
		}
	case http.MethodPut:
		if r.Header.Get("Content-Type") != "text/plain; charset=utf-8" {
			http.Error(w, "Expected UTF-8 text", http.StatusUnsupportedMediaType)
			return
		}
		b, err := io.ReadAll(http.MaxBytesReader(w, r.Body, limit))
		if err != nil || !validText(b) {
			http.Error(w, "Invalid workspace content", http.StatusBadRequest)
			return
		}
		if err := f.write(name, b); err != nil {
			http.Error(w, "Unavailable", http.StatusServiceUnavailable)
			return
		}
		w.WriteHeader(http.StatusNoContent)
	default:
		w.Header().Set("Allow", "GET, PUT")
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
	}
}

func requiredID(env, prefix string) string {
	s := os.Getenv(env)
	if !strings.HasPrefix(s, prefix) || !id.MatchString(strings.TrimPrefix(s, prefix)) {
		log.Fatalf("invalid %s", env)
	}
	return s
}

func main() {
	ns := requiredID("OCC_NAMESPACE_ID", "ns_")
	agent := requiredID("OCC_AGENT_ID", "agt_")
	rev := requiredID("OCC_REVISION_ID", "rev_")
	raw, err := os.ReadFile("/etc/workspace-tls/api-key")
	if err != nil || !keyPattern.Match(raw) {
		log.Fatal("invalid workspace service key")
	}
	root, err := os.OpenRoot("/workspace")
	if err != nil {
		log.Fatal("workspace volume unavailable")
	}
	defer root.Close()
	server := http.Server{
		Addr: ":8443", Handler: files{root: root, key: string(raw), prefix: "/workspace/" + ns + "/" + agent + "/" + rev + "/"},
		ReadHeaderTimeout: 4 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 10 * time.Second,
		IdleTimeout: 15 * time.Second, MaxHeaderBytes: 16 * 1024,
	}
	log.Fatal(server.ListenAndServeTLS("/etc/workspace-tls/tls.crt", "/etc/workspace-tls/tls.key"))
}
