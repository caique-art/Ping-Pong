//go:build !windows

package main

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"time"
)

func fileExists(path string) bool {
	if path == "" {
		return false
	}
	info, err := os.Stat(path)
	return err == nil && !info.IsDir()
}

func writeAttachedStdout(text string) bool {
	_, _ = os.Stdout.WriteString(text)
	_ = os.Stdout.Sync()
	return true
}

func showInfoDialog(title, message string) {
	fmt.Printf("%s\n%s\n", title, message)
}

func showErrorDialog(title, message string) {
	fmt.Fprintf(os.Stderr, "[ERRO] %s: %s\n", title, message)
}

func openDefaultBrowser(targetURL string) error {
	var cmd *exec.Cmd
	if runtime.GOOS == "darwin" {
		cmd = exec.Command("open", targetURL)
	} else {
		cmd = exec.Command("xdg-open", targetURL)
	}
	return cmd.Start()
}

func findAppBrowser() string {
	candidates := []string{
		"google-chrome",
		"chromium",
		"chromium-browser",
		"microsoft-edge",
		"brave-browser",
	}
	for _, name := range candidates {
		if p, err := exec.LookPath(name); err == nil {
			return p
		}
	}
	if runtime.GOOS == "darwin" {
		macPaths := []string{
			"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
			"/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
			"/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
		}
		for _, p := range macPaths {
			if fileExists(p) {
				return p
			}
		}
	}
	return ""
}

func openWebAppWindow(targetURL string) bool {
	browser := findAppBrowser()
	if browser == "" {
		return false
	}
	profileDir := filepath.Join(os.TempDir(), "SuperPingPongTennis_Profile")
	args := []string{
		"--app=" + targetURL,
		"--window-size=1320,820",
		"--user-data-dir=" + profileDir,
		"--no-first-run",
		"--no-default-browser-check",
	}
	cmd := exec.Command(browser, args...)
	if err := cmd.Start(); err != nil {
		return false
	}
	go func() {
		_ = cmd.Wait()
	}()
	return true
}

func discoverPythonCandidates(exeDir string) []string {
	var cands []string
	venvPy := filepath.Join(exeDir, ".venv", "bin", "python")
	if fileExists(venvPy) {
		cands = append(cands, venvPy)
	}
	for _, name := range []string{"python3", "python"} {
		if p, err := exec.LookPath(name); err == nil {
			cands = append(cands, p)
		}
	}
	return cands
}

func probePython(pyExe string, requirePygame bool) bool {
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()

	expr := "import sys"
	if requirePygame {
		expr = "import pygame"
	}
	cmd := exec.CommandContext(ctx, pyExe, "-c", expr)
	return cmd.Run() == nil
}

func tryLaunchPython(exeDir string, requirePygame bool, pyArgs []string) (bool, error) {
	mainPy := filepath.Join(exeDir, "main.py")
	if !fileExists(mainPy) {
		return false, nil
	}

	for _, pyExe := range discoverPythonCandidates(exeDir) {
		if !probePython(pyExe, requirePygame) {
			continue
		}
		args := append([]string{mainPy}, pyArgs...)
		cmd := exec.Command(pyExe, args...)
		cmd.Dir = exeDir
		cmd.Stdin = os.Stdin
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		if err := cmd.Run(); err != nil {
			return true, err
		}
		return true, nil
	}
	return false, nil
}
