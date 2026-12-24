package main

import (
	"bytes"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func TestEmbeddedHTMLMatchesRepoFile(t *testing.T) {
	repoHTMLPath := filepath.Join("..", webHTMLFilename)
	repoBytes, err := os.ReadFile(repoHTMLPath)
	if err != nil {
		t.Fatalf("failed to read %s: %v", repoHTMLPath, err)
	}
	if !bytes.Equal(embeddedWebHTML, repoBytes) {
		t.Fatalf("embeddedWebHTML (%d bytes) does not match %s (%d bytes) byte-for-byte",
			len(embeddedWebHTML), repoHTMLPath, len(repoBytes))
	}

	embeddedCopyPath := "embedded_web.html"
	copyBytes, err := os.ReadFile(embeddedCopyPath)
	if err != nil {
		t.Fatalf("failed to read %s: %v", embeddedCopyPath, err)
	}
	if !bytes.Equal(copyBytes, repoBytes) {
		t.Fatalf("%s does not match %s byte-for-byte", embeddedCopyPath, repoHTMLPath)
	}
}

func TestLiveDiskOverrideAndEmbeddedFallback(t *testing.T) {
	tmpDir := t.TempDir()

	// 1. No disk file -> falls back to embeddedWebHTML.
	srvNoDisk := NewGameServer(tmpDir, false, DefaultHeartbeatConfig())
	defer srvNoDisk.Stop()

	for _, reqPath := range []string{"/", "/" + webHTMLFilename} {
		req := httptest.NewRequest(http.MethodGet, reqPath, nil)
		rec := httptest.NewRecorder()
		srvNoDisk.ServeHTTP(rec, req)

		if rec.Code != http.StatusOK {
			t.Fatalf("GET %s expected 200, got %d", reqPath, rec.Code)
		}
		if got := rec.Header().Get("Cache-Control"); got != "no-store" {
			t.Fatalf("GET %s expected Cache-Control=no-store, got %q", reqPath, got)
		}
		if !bytes.Equal(rec.Body.Bytes(), embeddedWebHTML) {
			t.Fatalf("GET %s expected embedded HTML fallback when disk file absent", reqPath)
		}
	}

	// 2. Disk file present -> live-disk override serves disk content immediately.
	diskHTMLPath := filepath.Join(tmpDir, webHTMLFilename)
	diskV1 := []byte("<html><body><h1>LIVE V1</h1></body></html>")
	if err := os.WriteFile(diskHTMLPath, diskV1, 0o644); err != nil {
		t.Fatalf("failed to write live disk HTML: %v", err)
	}

	req1 := httptest.NewRequest(http.MethodGet, "/", nil)
	rec1 := httptest.NewRecorder()
	srvNoDisk.ServeHTTP(rec1, req1)
	if !bytes.Equal(rec1.Body.Bytes(), diskV1) {
		t.Fatalf("expected live disk v1 HTML, got %q", rec1.Body.String())
	}
	if got := rec1.Header().Get("Cache-Control"); got != "no-store" {
		t.Fatalf("expected Cache-Control=no-store for live disk override, got %q", got)
	}

	// 3. Updating disk file reflects on next request without restart/rebuild.
	diskV2 := []byte("<html><body><h1>LIVE V2</h1></body></html>")
	if err := os.WriteFile(diskHTMLPath, diskV2, 0o644); err != nil {
		t.Fatalf("failed to update live disk HTML: %v", err)
	}
	req2 := httptest.NewRequest(http.MethodGet, "/"+webHTMLFilename, nil)
	rec2 := httptest.NewRecorder()
	srvNoDisk.ServeHTTP(rec2, req2)
	if !bytes.Equal(rec2.Body.Bytes(), diskV2) {
		t.Fatalf("expected live disk v2 HTML, got %q", rec2.Body.String())
	}
}

func TestHeartbeatScriptInjection(t *testing.T) {
	tmpDir := t.TempDir()
	diskHTMLPath := filepath.Join(tmpDir, webHTMLFilename)
	// Test case-insensitive </BODY> matching + UTF-8 content before tag.
	customHTML := "<!DOCTYPE html><html><BODY><p>Edição Especial — PING PONG</p></BODY></html>"
	if err := os.WriteFile(diskHTMLPath, []byte(customHTML), 0o644); err != nil {
		t.Fatalf("write failed: %v", err)
	}

	// Heartbeat enabled -> injects script right before </BODY>.
	srvHB := NewGameServer(tmpDir, true, DefaultHeartbeatConfig())
	defer srvHB.Stop()

	rec := httptest.NewRecorder()
	srvHB.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/", nil))
	body := rec.Body.String()

	idxScript := strings.Index(body, "/__ping")
	idxCloseBody := strings.LastIndex(strings.ToUpper(body), "</BODY>")
	if idxScript == -1 || idxCloseBody == -1 {
		t.Fatalf("expected heartbeat script and </BODY> in response, got:\n%s", body)
	}
	if idxScript >= idxCloseBody {
		t.Fatalf("expected heartbeat script before </BODY>, got script=%d closeBody=%d", idxScript, idxCloseBody)
	}
	for _, needle := range []string{"/__ping", "no-store", "2000", "sendBeacon('/__bye')", "pagehide", "beforeunload"} {
		if !strings.Contains(body, needle) {
			t.Fatalf("injected heartbeat script missing %q", needle)
		}
	}

	// Heartbeat disabled (--no-open) -> no injection.
	srvNoHB := NewGameServer(tmpDir, false, DefaultHeartbeatConfig())
	defer srvNoHB.Stop()

	recNoHB := httptest.NewRecorder()
	srvNoHB.ServeHTTP(recNoHB, httptest.NewRequest(http.MethodGet, "/", nil))
	if recNoHB.Body.String() != customHTML {
		t.Fatalf("expected unmodified HTML when heartbeat disabled")
	}
}

func TestStaticFileServingAndPathTraversal(t *testing.T) {
	parentDir := t.TempDir()
	exeDir := filepath.Join(parentDir, "app")
	assetsDir := filepath.Join(exeDir, "assets")
	if err := os.MkdirAll(assetsDir, 0o755); err != nil {
		t.Fatalf("mkdir failed: %v", err)
	}

	outsideSecret := filepath.Join(parentDir, "secret.txt")
	if err := os.WriteFile(outsideSecret, []byte("TOP_SECRET"), 0o644); err != nil {
		t.Fatalf("write secret failed: %v", err)
	}
	assetFile := filepath.Join(assetsDir, "hello.txt")
	if err := os.WriteFile(assetFile, []byte("ASSET_OK"), 0o644); err != nil {
		t.Fatalf("write asset failed: %v", err)
	}

	srv := NewGameServer(exeDir, false, DefaultHeartbeatConfig())
	defer srv.Stop()

	// Valid static file works.
	recOK := httptest.NewRecorder()
	srv.ServeHTTP(recOK, httptest.NewRequest(http.MethodGet, "/assets/hello.txt", nil))
	if recOK.Code != http.StatusOK || recOK.Body.String() != "ASSET_OK" {
		t.Fatalf("expected 200 ASSET_OK, got %d %q", recOK.Code, recOK.Body.String())
	}

	// Missing static file -> 404.
	rec404 := httptest.NewRecorder()
	srv.ServeHTTP(rec404, httptest.NewRequest(http.MethodGet, "/assets/missing.txt", nil))
	if rec404.Code != http.StatusNotFound {
		t.Fatalf("expected 404 for missing file, got %d", rec404.Code)
	}

	// Traversal attempts must be rejected and never leak outside file.
	for _, badPath := range []string{
		"/../secret.txt",
		"/assets/../../secret.txt",
		"/%2e%2e/secret.txt",
		"/assets/..\\..\\secret.txt",
	} {
		recBad := httptest.NewRecorder()
		srv.ServeHTTP(recBad, httptest.NewRequest(http.MethodGet, badPath, nil))
		if recBad.Code != http.StatusForbidden {
			t.Fatalf("path %q expected 403 Forbidden, got %d", badPath, recBad.Code)
		}
		if strings.Contains(recBad.Body.String(), "TOP_SECRET") {
			t.Fatalf("path %q leaked secret content", badPath)
		}
	}
}

func TestHeartbeatInitialTimeout(t *testing.T) {
	srv := NewGameServer("", true, HeartbeatConfig{
		InitialTimeout: 60 * time.Millisecond,
		IdleTimeout:    200 * time.Millisecond,
		ByeGracePeriod: 60 * time.Millisecond,
	})
	defer srv.Stop()

	select {
	case <-srv.ShutdownCh():
	case <-time.After(1 * time.Second):
		t.Fatalf("expected server to shut down on initial connection timeout")
	}
}

func TestHeartbeatPingKeepsAliveAndIdleShutsDown(t *testing.T) {
	cfg := HeartbeatConfig{
		InitialTimeout: 400 * time.Millisecond,
		IdleTimeout:    120 * time.Millisecond,
		ByeGracePeriod: 60 * time.Millisecond,
	}
	srv := NewGameServer("", true, cfg)
	defer srv.Stop()

	ts := httptest.NewServer(srv)
	defer ts.Close()

	// Initial page load.
	resp, err := http.Get(ts.URL + "/")
	if err != nil {
		t.Fatalf("GET / failed: %v", err)
	}
	_, _ = io.Copy(io.Discard, resp.Body)
	resp.Body.Close()

	// Keep pinging every 40ms for 240ms (> 2 * IdleTimeout); server must stay alive.
	for i := 0; i < 6; i++ {
		time.Sleep(40 * time.Millisecond)
		pingResp, err := http.Get(ts.URL + "/__ping")
		if err != nil {
			t.Fatalf("GET /__ping failed: %v", err)
		}
		if pingResp.StatusCode != http.StatusNoContent {
			t.Fatalf("expected 204 from /__ping, got %d", pingResp.StatusCode)
		}
		pingResp.Body.Close()

		select {
		case <-srv.ShutdownCh():
			t.Fatalf("server shut down prematurely while receiving /__ping (iteration %d)", i)
		default:
		}
	}

	// Stop pinging -> should shut down after IdleTimeout (120ms).
	select {
	case <-srv.ShutdownCh():
	case <-time.After(1 * time.Second):
		t.Fatalf("expected server to shut down after idle timeout when pings stopped")
	}
}

func TestHeartbeatByeGraceAndReloadCancel(t *testing.T) {
	cfg := HeartbeatConfig{
		InitialTimeout: 500 * time.Millisecond,
		IdleTimeout:    500 * time.Millisecond,
		ByeGracePeriod: 120 * time.Millisecond,
	}

	// Case 1: /__bye without reload shuts down after grace period.
	t.Run("bye_triggers_shutdown", func(t *testing.T) {
		srv := NewGameServer("", true, cfg)
		defer srv.Stop()
		ts := httptest.NewServer(srv)
		defer ts.Close()

		resp, err := http.Get(ts.URL + "/")
		if err != nil {
			t.Fatalf("GET / failed: %v", err)
		}
		resp.Body.Close()

		byeResp, err := http.Post(ts.URL+"/__bye", "text/plain", nil)
		if err != nil {
			t.Fatalf("POST /__bye failed: %v", err)
		}
		if byeResp.StatusCode != http.StatusNoContent {
			t.Fatalf("expected 204 from /__bye, got %d", byeResp.StatusCode)
		}
		byeResp.Body.Close()

		// Should NOT have shut down immediately before grace period.
		select {
		case <-srv.ShutdownCh():
			t.Fatalf("server shut down before bye grace period elapsed")
		case <-time.After(40 * time.Millisecond):
		}

		// Should shut down once grace period finishes.
		select {
		case <-srv.ShutdownCh():
		case <-time.After(1 * time.Second):
			t.Fatalf("server did not shut down after bye grace period")
		}
	})

	// Case 2: reload (GET /) within grace period cancels shutdown.
	t.Run("reload_cancels_bye", func(t *testing.T) {
		srv := NewGameServer("", true, cfg)
		defer srv.Stop()
		ts := httptest.NewServer(srv)
		defer ts.Close()

		resp, err := http.Get(ts.URL + "/")
		if err != nil {
			t.Fatalf("GET / failed: %v", err)
		}
		resp.Body.Close()

		byeResp, err := http.Post(ts.URL+"/__bye", "text/plain", nil)
		if err != nil {
			t.Fatalf("POST /__bye failed: %v", err)
		}
		byeResp.Body.Close()

		time.Sleep(40 * time.Millisecond)

		// Reload arrives during 120ms grace period.
		reloadResp, err := http.Get(ts.URL + "/")
		if err != nil {
			t.Fatalf("reload GET / failed: %v", err)
		}
		reloadResp.Body.Close()

		// Wait past the original 120ms grace period -> must NOT shut down.
		select {
		case <-srv.ShutdownCh():
			t.Fatalf("reload within grace period should have cancelled shutdown")
		case <-time.After(150 * time.Millisecond):
		}
	})

	// Case 3: /__ping within grace period also cancels shutdown.
	t.Run("ping_cancels_bye", func(t *testing.T) {
		srv := NewGameServer("", true, cfg)
		defer srv.Stop()
		ts := httptest.NewServer(srv)
		defer ts.Close()

		resp, err := http.Get(ts.URL + "/")
		if err != nil {
			t.Fatalf("GET / failed: %v", err)
		}
		resp.Body.Close()

		byeResp, err := http.Post(ts.URL+"/__bye", "text/plain", nil)
		if err != nil {
			t.Fatalf("POST /__bye failed: %v", err)
		}
		byeResp.Body.Close()

		time.Sleep(40 * time.Millisecond)

		pingResp, err := http.Get(ts.URL + "/__ping")
		if err != nil {
			t.Fatalf("GET /__ping failed: %v", err)
		}
		pingResp.Body.Close()

		select {
		case <-srv.ShutdownCh():
			t.Fatalf("/__ping within grace period should have cancelled shutdown")
		case <-time.After(150 * time.Millisecond):
		}
	})
}

func TestCLIFlagParsing(t *testing.T) {
	opts, err := parseCLIArgs(nil)
	if err != nil {
		t.Fatalf("default parse failed: %v", err)
	}
	if opts.Mode != modeAuto || opts.Port != 0 || opts.NoOpen {
		t.Fatalf("unexpected defaults: %+v", opts)
	}

	opts, err = parseCLIArgs([]string{"--web", "--port", "8765", "--no-open"})
	if err != nil {
		t.Fatalf("parse --web failed: %v", err)
	}
	if opts.Mode != modeWeb || opts.Port != 8765 || !opts.NoOpen {
		t.Fatalf("unexpected web options: %+v", opts)
	}

	opts, err = parseCLIArgs([]string{
		"--python",
		"--difficulty", "hard",
		"--control=hybrid",
		"--camera-mode", "hand",
		"--camera-index", "1",
		"--quick-start",
	})
	if err != nil {
		t.Fatalf("parse --python failed: %v", err)
	}
	if opts.Mode != modePython {
		t.Fatalf("expected modePython, got %v", opts.Mode)
	}
	wantGameArgs := []string{
		"--difficulty", "hard",
		"--control", "hybrid",
		"--camera-mode", "hand",
		"--camera-index", "1",
		"--quick-start",
	}
	if !reflect.DeepEqual(opts.GameArgs, wantGameArgs) {
		t.Fatalf("unexpected GameArgs:\n got: %#v\nwant: %#v", opts.GameArgs, wantGameArgs)
	}

	opts, err = parseCLIArgs([]string{"--tk", "--port=9001"})
	if err != nil {
		t.Fatalf("parse --tk failed: %v", err)
	}
	if opts.Mode != modeTk || opts.Port != 9001 {
		t.Fatalf("unexpected tk options: %+v", opts)
	}

	opts, err = parseCLIArgs([]string{"--browser", "--version", "--help"})
	if err != nil {
		t.Fatalf("parse --browser/--version/--help failed: %v", err)
	}
	if opts.Mode != modeBrowser || !opts.ShowVersion || !opts.ShowHelp {
		t.Fatalf("unexpected flags: %+v", opts)
	}

	if _, err := parseCLIArgs([]string{"--port", "abc"}); err == nil {
		t.Fatalf("expected error for non-integer port")
	}
	if _, err := parseCLIArgs([]string{"--port", "70000"}); err == nil {
		t.Fatalf("expected error for out-of-range port")
	}
	if _, err := parseCLIArgs([]string{"--unknown-flag"}); err == nil {
		t.Fatalf("expected error for unknown flag")
	}
}
