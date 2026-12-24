package main

import (
	"context"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const (
	appTitle   = "Super Ping-Pong Tennis"
	appVersion = "1.0.0"
)

type launchMode string

const (
	modeAuto    launchMode = "auto"
	modeWeb     launchMode = "web"
	modePython  launchMode = "python"
	modeTk      launchMode = "tk"
	modeBrowser launchMode = "browser"
)

type cliOptions struct {
	Mode        launchMode
	Port        int
	NoOpen      bool
	ShowHelp    bool
	ShowVersion bool
	GameArgs    []string
}

func parseCLIArgs(args []string) (cliOptions, error) {
	opts := cliOptions{
		Mode: modeAuto,
		Port: 0,
	}

	readValue := func(flag string, idx int, inlineVal string, hasInline bool) (string, int, error) {
		if hasInline {
			if inlineVal == "" {
				return "", idx, fmt.Errorf("a opção %s exige um valor", flag)
			}
			return inlineVal, idx, nil
		}
		if idx+1 >= len(args) {
			return "", idx, fmt.Errorf("a opção %s exige um valor", flag)
		}
		return args[idx+1], idx + 1, nil
	}

	for i := 0; i < len(args); i++ {
		arg := args[i]
		name := arg
		inlineVal := ""
		hasInline := false
		if eq := strings.IndexByte(arg, '='); eq != -1 {
			name = arg[:eq]
			inlineVal = arg[eq+1:]
			hasInline = true
		}

		switch name {
		case "--auto":
			opts.Mode = modeAuto
		case "--web":
			opts.Mode = modeWeb
		case "--python":
			opts.Mode = modePython
		case "--tk":
			opts.Mode = modeTk
		case "--browser":
			opts.Mode = modeBrowser
		case "--no-open":
			opts.NoOpen = true
		case "--help", "-help", "-h":
			opts.ShowHelp = true
		case "--version", "-version":
			opts.ShowVersion = true
		case "--port":
			val, nextI, err := readValue("--port", i, inlineVal, hasInline)
			if err != nil {
				return opts, err
			}
			i = nextI
			p, err := strconv.Atoi(val)
			if err != nil || p < 0 || p > 65535 {
				return opts, fmt.Errorf("porta inválida: %q (use um número entre 0 e 65535)", val)
			}
			opts.Port = p
		case "--difficulty", "--control", "--camera-mode", "--camera-index":
			val, nextI, err := readValue(name, i, inlineVal, hasInline)
			if err != nil {
				return opts, err
			}
			i = nextI
			opts.GameArgs = append(opts.GameArgs, name, val)
		case "--quick-start":
			opts.GameArgs = append(opts.GameArgs, "--quick-start")
		default:
			return opts, fmt.Errorf("opção desconhecida: %s (use --help para ver as opções)", arg)
		}
	}

	return opts, nil
}

func helpText() string {
	return fmt.Sprintf(`%s — Launcher Nativo (v%s)

Uso:
  SuperPingPongTennis.exe [opções]

Modos de execução:
  --auto              Modo automático (padrão): inicia Python+Pygame se disponível;
                      caso contrário abre a Versão Web em janela de aplicativo.
  --web               Força a Versão Web em janela nativa de aplicativo (Edge/Chrome/Brave).
  --browser           Abre a Versão Web no navegador padrão do sistema.
  --python            Força a execução via Python (main.py, com fallback Tkinter).
  --tk                Força o modo nativo Tkinter (main.py --tk).

Servidor Web local:
  --port <N>          Porta HTTP local (padrão: 0 = porta automática).
  --no-open           Inicia apenas o servidor HTTP (imprime URL: ...) sem abrir janela.

Opções do jogo (repassadas ao main.py):
  --difficulty <id>   Dificuldade da IA (easy, normal, hard).
  --control <modo>    Modo de controle (keyboard, camera, hybrid).
  --camera-mode <m>   Rastreamento da câmera (hand, color, motion).
  --camera-index <n>  Índice da webcam (0, 1...).
  --quick-start       Inicia a partida imediatamente pulando o menu.

Outras opções:
  --version           Exibe a versão do launcher.
  --help, -h          Exibe esta mensagem de ajuda.
`, appTitle, appVersion)
}

func versionText() string {
	return fmt.Sprintf("%s Launcher v%s\n", appTitle, appVersion)
}

func resolveExeDir() string {
	exePath, err := os.Executable()
	if err != nil {
		wd, _ := os.Getwd()
		return wd
	}
	if resolved, err := filepath.EvalSymlinks(exePath); err == nil {
		exePath = resolved
	}
	return filepath.Dir(exePath)
}

func pythonMissingMessage(exeDir string, mode launchMode) string {
	mainPy := filepath.Join(exeDir, "main.py")
	flag := "--" + string(mode)
	if !fileExists(mainPy) {
		return fmt.Sprintf(
			"O arquivo main.py não foi encontrado na pasta:\n%s\n\nExecute o SuperPingPongTennis.exe sem %s para jogar diretamente no modo App com a versão embutida!",
			exeDir, flag,
		)
	}
	return fmt.Sprintf(
		"Python 3 não foi encontrado neste computador.\n\nPara jogar com Python, instale o Python 3 em https://www.python.org/downloads/.\nOu execute o SuperPingPongTennis.exe sem %s para abrir imediatamente o jogo completo no modo App (sem precisar de Python)!",
		flag,
	)
}

func runWebServer(opts cliOptions, exeDir string) int {
	enableHeartbeat := !opts.NoOpen
	addr := fmt.Sprintf("127.0.0.1:%d", opts.Port)

	ln, err := net.Listen("tcp", addr)
	if err != nil {
		msg := fmt.Sprintf("Não foi possível iniciar o servidor local em %s: %v", addr, err)
		if !writeAttachedStdout(msg + "\n") {
			showErrorDialog(appTitle, msg)
		}
		return 1
	}

	actualPort := ln.Addr().(*net.TCPAddr).Port
	gameURL := fmt.Sprintf("http://127.0.0.1:%d/%s", actualPort, webHTMLFilename)

	gameSrv := NewGameServer(exeDir, enableHeartbeat, DefaultHeartbeatConfig())
	defer gameSrv.Stop()

	httpSrv := &http.Server{
		Handler:           gameSrv,
		ReadHeaderTimeout: 10 * time.Second,
	}

	serveErrCh := make(chan error, 1)
	go func() {
		err := httpSrv.Serve(ln)
		if err != nil && !errors.Is(err, http.ErrServerClosed) {
			serveErrCh <- err
			return
		}
		serveErrCh <- nil
	}()

	if opts.NoOpen {
		_ = writeAttachedStdout(fmt.Sprintf("URL: %s\n", gameURL))
	} else if opts.Mode == modeBrowser {
		if err := openDefaultBrowser(gameURL); err != nil {
			showErrorDialog(appTitle, fmt.Sprintf("Não foi possível abrir o navegador automaticamente.\n\nAbra manualmente:\n%s", gameURL))
		}
	} else {
		if !openWebAppWindow(gameURL) {
			if err := openDefaultBrowser(gameURL); err != nil {
				showErrorDialog(appTitle, fmt.Sprintf("Não foi possível abrir a janela do jogo automaticamente.\n\nAbra manualmente no navegador:\n%s", gameURL))
			}
		}
	}

	sigCtx, stopSignals := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stopSignals()

	select {
	case <-sigCtx.Done():
	case <-gameSrv.ShutdownCh():
	case err := <-serveErrCh:
		if err != nil {
			showErrorDialog(appTitle, fmt.Sprintf("Erro no servidor HTTP local: %v", err))
			return 1
		}
		return 0
	}

	shutdownCtx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	_ = httpSrv.Shutdown(shutdownCtx)
	<-serveErrCh
	return 0
}

func run(args []string, exeDir string) int {
	opts, err := parseCLIArgs(args)
	if err != nil {
		msg := fmt.Sprintf("Erro nos argumentos: %v", err)
		if !writeAttachedStdout(msg + "\n") {
			showErrorDialog(appTitle, msg)
		}
		return 1
	}

	if opts.ShowHelp {
		txt := helpText()
		if !writeAttachedStdout(txt) {
			showInfoDialog(appTitle+" — Ajuda", txt)
		}
		return 0
	}

	if opts.ShowVersion {
		txt := versionText()
		if !writeAttachedStdout(txt) {
			showInfoDialog(appTitle+" — Versão", strings.TrimSpace(txt))
		}
		return 0
	}

	if opts.NoOpen && opts.Mode != modePython && opts.Mode != modeTk {
		return runWebServer(opts, exeDir)
	}

	switch opts.Mode {
	case modePython:
		launched, pyErr := tryLaunchPython(exeDir, false, opts.GameArgs)
		if !launched {
			showErrorDialog(appTitle+" — Python não encontrado", pythonMissingMessage(exeDir, modePython))
			return 1
		}
		if pyErr != nil {
			return 1
		}
		return 0

	case modeTk:
		pyArgs := append([]string{"--tk"}, opts.GameArgs...)
		launched, pyErr := tryLaunchPython(exeDir, false, pyArgs)
		if !launched {
			showErrorDialog(appTitle+" — Python não encontrado", pythonMissingMessage(exeDir, modeTk))
			return 1
		}
		if pyErr != nil {
			return 1
		}
		return 0

	case modeAuto:
		launched, pyErr := tryLaunchPython(exeDir, true, opts.GameArgs)
		if launched {
			if pyErr != nil {
				return 1
			}
			return 0
		}
		return runWebServer(opts, exeDir)

	case modeWeb, modeBrowser:
		return runWebServer(opts, exeDir)

	default:
		return runWebServer(opts, exeDir)
	}
}

func main() {
	os.Exit(run(os.Args[1:], resolveExeDir()))
}
