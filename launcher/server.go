package main

import (
	_ "embed"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

//go:embed embedded_web.html
var embeddedWebHTML []byte

const webHTMLFilename = "super_ping_pong_web.html"

const heartbeatScript = `
<script>
(function () {
  var sentBye = false;
  function ping() {
    try { fetch('/__ping', {cache:'no-store'}).catch(function () {}); } catch (e) {}
  }
  function bye() {
    if (sentBye) return;
    sentBye = true;
    try {
      if (navigator.sendBeacon) {
        navigator.sendBeacon('/__bye');
      } else {
        fetch('/__bye', { method: 'POST', keepalive: true }).catch(function () {});
      }
    } catch (e) {}
  }
  ping();
  setInterval(ping, 2000);
  window.addEventListener('pagehide', bye);
  window.addEventListener('beforeunload', bye);
  window.addEventListener('pageshow', function (ev) {
    if (ev && ev.persisted) {
      sentBye = false;
      ping();
    }
  });
})();
</script>
`

// HeartbeatConfig controls auto-shutdown timeouts when heartbeat lifecycle is enabled.
type HeartbeatConfig struct {
	InitialTimeout time.Duration
	IdleTimeout    time.Duration
	ByeGracePeriod time.Duration
}

// DefaultHeartbeatConfig returns the standard production heartbeat timeouts.
func DefaultHeartbeatConfig() HeartbeatConfig {
	return HeartbeatConfig{
		InitialTimeout: 30 * time.Second,
		IdleTimeout:    10 * time.Second,
		ByeGracePeriod: 4 * time.Second,
	}
}

func (c HeartbeatConfig) withDefaults() HeartbeatConfig {
	def := DefaultHeartbeatConfig()
	if c.InitialTimeout <= 0 {
		c.InitialTimeout = def.InitialTimeout
	}
	if c.IdleTimeout <= 0 {
		c.IdleTimeout = def.IdleTimeout
	}
	if c.ByeGracePeriod <= 0 {
		c.ByeGracePeriod = def.ByeGracePeriod
	}
	return c
}

type hbEvent int

const (
	hbPageHit hbEvent = iota
	hbPing
	hbBye
)

type heartbeatMonitor struct {
	cfg          HeartbeatConfig
	events       chan hbEvent
	stopCh       chan struct{}
	done         chan struct{}
	shutdownReq  chan struct{}
	stopOnce     sync.Once
	shutdownOnce sync.Once
}

func newHeartbeatMonitor(cfg HeartbeatConfig) *heartbeatMonitor {
	m := &heartbeatMonitor{
		cfg:         cfg.withDefaults(),
		events:      make(chan hbEvent, 64),
		stopCh:      make(chan struct{}),
		done:        make(chan struct{}),
		shutdownReq: make(chan struct{}),
	}
	go m.run()
	return m
}

func (m *heartbeatMonitor) triggerShutdown() {
	m.shutdownOnce.Do(func() {
		close(m.shutdownReq)
	})
}

func (m *heartbeatMonitor) ShutdownCh() <-chan struct{} {
	if m == nil {
		return nil
	}
	return m.shutdownReq
}

func (m *heartbeatMonitor) Stop() {
	if m == nil {
		return
	}
	m.stopOnce.Do(func() {
		close(m.stopCh)
	})
	<-m.done
}

func (m *heartbeatMonitor) notify(ev hbEvent) {
	if m == nil {
		return
	}
	select {
	case m.events <- ev:
	case <-m.stopCh:
	case <-m.done:
	}
}

func (m *heartbeatMonitor) run() {
	defer close(m.done)

	initialTimer := time.NewTimer(m.cfg.InitialTimeout)
	initialC := initialTimer.C
	defer initialTimer.Stop()

	var idleTimer *time.Timer
	var idleC <-chan time.Time

	var byeTimer *time.Timer
	var byeC <-chan time.Time

	stopTimer := func(t **time.Timer, c *<-chan time.Time) {
		if *t != nil {
			if !(*t).Stop() {
				select {
				case <-(*t).C:
				default:
				}
			}
			*t = nil
			*c = nil
		}
	}

	resetIdle := func() {
		stopTimer(&idleTimer, &idleC)
		idleTimer = time.NewTimer(m.cfg.IdleTimeout)
		idleC = idleTimer.C
	}

	startBye := func() {
		stopTimer(&byeTimer, &byeC)
		byeTimer = time.NewTimer(m.cfg.ByeGracePeriod)
		byeC = byeTimer.C
	}

	defer func() {
		stopTimer(&idleTimer, &idleC)
		stopTimer(&byeTimer, &byeC)
	}()

	connected := false

	for {
		select {
		case <-m.stopCh:
			return
		case <-initialC:
			initialC = nil
			if !connected {
				m.triggerShutdown()
				return
			}
		case <-idleC:
			m.triggerShutdown()
			return
		case <-byeC:
			m.triggerShutdown()
			return
		case ev := <-m.events:
			switch ev {
			case hbPageHit:
				if !connected {
					connected = true
					stopTimer(&initialTimer, &initialC)
					resetIdle()
				} else if byeTimer != nil {
					stopTimer(&byeTimer, &byeC)
					resetIdle()
				}
			case hbPing:
				if !connected {
					connected = true
					stopTimer(&initialTimer, &initialC)
				}
				stopTimer(&byeTimer, &byeC)
				resetIdle()
			case hbBye:
				if connected {
					startBye()
				}
			}
		}
	}
}

// GameServer serves the embedded or live-disk game HTML, static files from exeDir, and heartbeat endpoints.
type GameServer struct {
	exeDir          string
	enableHeartbeat bool
	hb              *heartbeatMonitor
	embeddedHTML    []byte
}

// NewGameServer builds a GameServer rooted at exeDir with optional heartbeat auto-shutdown.
func NewGameServer(exeDir string, enableHeartbeat bool, hbCfg HeartbeatConfig) *GameServer {
	var hb *heartbeatMonitor
	if enableHeartbeat {
		hb = newHeartbeatMonitor(hbCfg)
	}
	return &GameServer{
		exeDir:          exeDir,
		enableHeartbeat: enableHeartbeat,
		hb:              hb,
		embeddedHTML:    embeddedWebHTML,
	}
}

// ShutdownCh returns a channel closed when the heartbeat lifecycle determines the app window closed.
func (s *GameServer) ShutdownCh() <-chan struct{} {
	if s.hb == nil {
		return nil
	}
	return s.hb.ShutdownCh()
}

// Stop tears down the background heartbeat monitor goroutine cleanly.
func (s *GameServer) Stop() {
	if s.hb != nil {
		s.hb.Stop()
	}
}

func (s *GameServer) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if hasPathTraversal(r.URL.Path) || hasPathTraversal(r.URL.RawPath) {
		http.Error(w, "Forbidden", http.StatusForbidden)
		return
	}

	clean := path.Clean("/" + r.URL.Path)
	if strings.HasPrefix(clean, "/..") {
		http.Error(w, "Forbidden", http.StatusForbidden)
		return
	}

	switch clean {
	case "/__ping":
		w.Header().Set("Cache-Control", "no-store")
		if s.hb != nil {
			s.hb.notify(hbPing)
		}
		w.WriteHeader(http.StatusNoContent)
		return

	case "/__bye":
		w.Header().Set("Cache-Control", "no-store")
		if s.hb != nil {
			s.hb.notify(hbBye)
		}
		w.WriteHeader(http.StatusNoContent)
		return

	case "/", "/" + webHTMLFilename:
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			http.Error(w, "Method Not Allowed", http.StatusMethodNotAllowed)
			return
		}
		s.serveGameHTML(w, r)
		return
	}

	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		http.Error(w, "Method Not Allowed", http.StatusMethodNotAllowed)
		return
	}
	s.serveStaticFile(w, r, strings.TrimPrefix(clean, "/"))
}

func (s *GameServer) loadGameHTML() []byte {
	if s.exeDir != "" {
		diskPath := filepath.Join(s.exeDir, webHTMLFilename)
		if info, err := os.Stat(diskPath); err == nil && !info.IsDir() {
			if data, err := os.ReadFile(diskPath); err == nil {
				return data
			}
		}
	}
	return s.embeddedHTML
}

func (s *GameServer) serveGameHTML(w http.ResponseWriter, r *http.Request) {
	payload := s.loadGameHTML()
	if s.enableHeartbeat {
		if s.hb != nil {
			s.hb.notify(hbPageHit)
		}
		payload = injectHeartbeatScript(payload)
	}

	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(http.StatusOK)
	if r.Method != http.MethodHead {
		_, _ = w.Write(payload)
	}
}

func (s *GameServer) serveStaticFile(w http.ResponseWriter, r *http.Request, relSlash string) {
	if s.exeDir == "" || relSlash == "" {
		http.NotFound(w, r)
		return
	}

	target, info, forbidden, ok := safeResolveStatic(s.exeDir, relSlash)
	if forbidden {
		http.Error(w, "Forbidden", http.StatusForbidden)
		return
	}
	if !ok {
		http.NotFound(w, r)
		return
	}

	f, err := os.Open(target)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	defer f.Close()

	http.ServeContent(w, r, info.Name(), info.ModTime(), f)
}

func safeResolveStatic(baseDir, relSlash string) (string, os.FileInfo, bool, bool) {
	absBase, err := filepath.Abs(baseDir)
	if err != nil {
		return "", nil, false, false
	}
	absTarget, err := filepath.Abs(filepath.Join(absBase, filepath.FromSlash(relSlash)))
	if err != nil {
		return "", nil, true, false
	}

	rel, err := filepath.Rel(absBase, absTarget)
	if err != nil || rel == "." || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || filepath.IsAbs(rel) {
		return "", nil, true, false
	}

	info, err := os.Stat(absTarget)
	if err != nil || info.IsDir() {
		return "", nil, false, false
	}

	// Ensure symlinks cannot escape baseDir either.
	evalBase, err1 := filepath.EvalSymlinks(absBase)
	evalTarget, err2 := filepath.EvalSymlinks(absTarget)
	if err1 == nil && err2 == nil {
		evalRel, err := filepath.Rel(evalBase, evalTarget)
		if err != nil || evalRel == "." || evalRel == ".." || strings.HasPrefix(evalRel, ".."+string(filepath.Separator)) || filepath.IsAbs(evalRel) {
			return "", nil, true, false
		}
	}

	return absTarget, info, false, true
}

func hasPathTraversal(p string) bool {
	if p == "" {
		return false
	}
	if strings.Contains(p, "..") || strings.Contains(p, "\\") || strings.ContainsRune(p, 0) {
		return true
	}
	lower := strings.ToLower(p)
	return strings.Contains(lower, "%2e") || strings.Contains(lower, "%5c")
}

func injectHeartbeatScript(html []byte) []byte {
	idx := lastIndexFoldASCII(html, "</body>")
	out := make([]byte, 0, len(html)+len(heartbeatScript))
	if idx >= 0 {
		out = append(out, html[:idx]...)
		out = append(out, heartbeatScript...)
		out = append(out, html[idx:]...)
		return out
	}
	out = append(out, html...)
	out = append(out, heartbeatScript...)
	return out
}

func lastIndexFoldASCII(b []byte, target string) int {
	n := len(target)
	if n == 0 || len(b) < n {
		return -1
	}
	for i := len(b) - n; i >= 0; i-- {
		match := true
		for j := 0; j < n; j++ {
			c := b[i+j]
			if c >= 'A' && c <= 'Z' {
				c += 'a' - 'A'
			}
			if c != target[j] {
				match = false
				break
			}
		}
		if match {
			return i
		}
	}
	return -1
}
