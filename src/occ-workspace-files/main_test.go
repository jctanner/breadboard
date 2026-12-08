package main

import (
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestWorkspaceAPI(t *testing.T) {
	dir := t.TempDir()
	root, err := os.OpenRoot(dir)
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	f := files{root: root, key: "test-key", prefix: "/workspace/ns/agent/revision/"}
	call := func(method, path, key, body string, status int) string {
		t.Helper()
		r := httptest.NewRequest(method, path, strings.NewReader(body))
		r.Header.Set("X-Api-Key", key)
		r.Header.Set("Content-Type", "text/plain; charset=utf-8")
		w := httptest.NewRecorder()
		f.ServeHTTP(w, r)
		if w.Code != status {
			t.Fatalf("%s %s: got %d, want %d", method, path, w.Code, status)
		}
		return w.Body.String()
	}
	file := f.prefix + "SOUL.md"
	call("GET", file, "wrong", "", 401)
	call("GET", file, f.key, "", 404)
	call("PUT", file, f.key, "hello ☀", 204)
	if got := call("GET", file, f.key, "", 200); got != "hello ☀" {
		t.Fatal(got)
	}
	call("GET", f.prefix+"MEMORY.md", f.key, "", 404)
	call("GET", f.prefix+"%53OUL.md", f.key, "", 404)
	call("GET", "/workspace/ns/other/revision/SOUL.md", f.key, "", 404)
	call("GET", "/workspace/ns/agent/old/SOUL.md", f.key, "", 404)
	call("POST", file, f.key, "", 405)
	call("PUT", file, f.key, strings.Repeat("x", limit+1), 400)
	call("PUT", file, f.key, "nul\x00", 400)
	call("PUT", file, f.key, "\xff", 400)

	outside := filepath.Join(t.TempDir(), "secret")
	if err := os.WriteFile(outside, []byte("untouched"), 0600); err != nil {
		t.Fatal(err)
	}
	for _, link := range []struct {
		name   string
		create func(string, string) error
	}{
		{"USER.md", os.Symlink}, {"IDENTITY.md", os.Link},
	} {
		if err := link.create(outside, filepath.Join(dir, link.name)); err != nil {
			t.Fatal(err)
		}
		call("GET", f.prefix+link.name, f.key, "", 503)
		call("PUT", f.prefix+link.name, f.key, "changed", 503)
	}
	if b, err := os.ReadFile(outside); err != nil || string(b) != "untouched" {
		t.Fatal("external file changed", err)
	}
}
