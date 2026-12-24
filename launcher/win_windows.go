//go:build windows

package main

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"time"
	"unsafe"
)

const (
	createNoWindow      uint32  = 0x08000000
	swShowNormal        uintptr = 1
	mbOK                uintptr = 0x00000000
	mbIconError         uintptr = 0x00000010
	mbIconInformation   uintptr = 0x00000040
	mbSetForeground     uintptr = 0x00010000
	attachParentProcess uintptr = ^uintptr(0)
	fileTypeUnknown     uintptr = 0
)

var (
	shell32           = syscall.NewLazyDLL("shell32.dll")
	procShellExecuteW = shell32.NewProc("ShellExecuteW")

	user32          = syscall.NewLazyDLL("user32.dll")
	procMessageBoxW = user32.NewProc("MessageBoxW")

	kernel32          = syscall.NewLazyDLL("kernel32.dll")
	procAttachConsole = kernel32.NewProc("AttachConsole")
	procGetFileType   = kernel32.NewProc("GetFileType")
)

type pythonCandidate struct {
	probeExe        string
	probePrefixArgs []string
	guiExe          string
	guiPrefixArgs   []string
	guiIsWindowless bool
}

func fileExists(path string) bool {
	if path == "" {
		return false
	}
	info, err := os.Stat(path)
	return err == nil && !info.IsDir()
}

func isValidHandle(h syscall.Handle) bool {
	if h == 0 || h == syscall.InvalidHandle {
		return false
	}
	ft, _, _ := procGetFileType.Call(uintptr(h))
	return ft != fileTypeUnknown
}

func writeAttachedStdout(text string) bool {
	h, err := syscall.GetStdHandle(syscall.STD_OUTPUT_HANDLE)
	if err == nil && isValidHandle(h) {
		_, _ = os.Stdout.WriteString(text)
		_ = os.Stdout.Sync()
		return true
	}

	attached, _, _ := procAttachConsole.Call(attachParentProcess)
	if attached == 0 {
		return false
	}

	h, err = syscall.GetStdHandle(syscall.STD_OUTPUT_HANDLE)
	if err == nil && isValidHandle(h) {
		_, _ = syscall.Write(h, []byte(text))
		return true
	}

	f, err := os.OpenFile("CONOUT$", os.O_WRONLY, 0)
	if err != nil {
		return false
	}
	defer f.Close()
	_, _ = f.WriteString(text)
	return true
}

func showMessageBox(title, message string, flags uintptr) {
	tPtr, err1 := syscall.UTF16PtrFromString(title)
	mPtr, err2 := syscall.UTF16PtrFromString(message)
	if err1 != nil || err2 != nil {
		return
	}
	_, _, _ = procMessageBoxW.Call(
		0,
		uintptr(unsafe.Pointer(mPtr)),
		uintptr(unsafe.Pointer(tPtr)),
		flags,
	)
}

func showInfoDialog(title, message string) {
	showMessageBox(title, message, mbOK|mbIconInformation|mbSetForeground)
}

func showErrorDialog(title, message string) {
	_ = writeAttachedStdout(message + "\n")
	showMessageBox(title, message, mbOK|mbIconError|mbSetForeground)
}

func openDefaultBrowser(targetURL string) error {
	opPtr, err := syscall.UTF16PtrFromString("open")
	if err != nil {
		return err
	}
	urlPtr, err := syscall.UTF16PtrFromString(targetURL)
	if err != nil {
		return err
	}
	ret, _, callErr := procShellExecuteW.Call(
		0,
		uintptr(unsafe.Pointer(opPtr)),
		uintptr(unsafe.Pointer(urlPtr)),
		0,
		0,
		swShowNormal,
	)
	if ret <= 32 {
		if callErr != nil && callErr != syscall.Errno(0) {
			return fmt.Errorf("ShellExecuteW falhou (código %d): %w", ret, callErr)
		}
		return fmt.Errorf("ShellExecuteW falhou (código %d)", ret)
	}
	return nil
}

func findAppBrowser() string {
	pf86 := os.Getenv("ProgramFiles(x86)")
	pf := os.Getenv("ProgramFiles")
	localApp := os.Getenv("LocalAppData")

	var candidates []string
	addIfNonEmpty := func(base string, parts ...string) {
		if base == "" {
			return
		}
		all := append([]string{base}, parts...)
		candidates = append(candidates, filepath.Join(all...))
	}

	// 1. Microsoft Edge
	addIfNonEmpty(pf86, "Microsoft", "Edge", "Application", "msedge.exe")
	addIfNonEmpty(pf, "Microsoft", "Edge", "Application", "msedge.exe")
	addIfNonEmpty(localApp, "Microsoft", "Edge", "Application", "msedge.exe")
	if p, err := exec.LookPath("msedge.exe"); err == nil {
		candidates = append(candidates, p)
	}

	// 2. Google Chrome
	addIfNonEmpty(pf, "Google", "Chrome", "Application", "chrome.exe")
	addIfNonEmpty(pf86, "Google", "Chrome", "Application", "chrome.exe")
	addIfNonEmpty(localApp, "Google", "Chrome", "Application", "chrome.exe")
	if p, err := exec.LookPath("chrome.exe"); err == nil {
		candidates = append(candidates, p)
	}

	// 3. Brave Browser
	addIfNonEmpty(pf, "BraveSoftware", "Brave-Browser", "Application", "brave.exe")
	addIfNonEmpty(pf86, "BraveSoftware", "Brave-Browser", "Application", "brave.exe")
	addIfNonEmpty(localApp, "BraveSoftware", "Brave-Browser", "Application", "brave.exe")
	if p, err := exec.LookPath("brave.exe"); err == nil {
		candidates = append(candidates, p)
	}

	for _, c := range candidates {
		if fileExists(c) {
			return c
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

func discoverPythonCandidates(exeDir string) []pythonCandidate {
	var cands []pythonCandidate

	// 1. <exeDir>\.venv\Scripts\pythonw.exe (probe with sibling python.exe)
	venvW := filepath.Join(exeDir, ".venv", "Scripts", "pythonw.exe")
	venvPy := filepath.Join(exeDir, ".venv", "Scripts", "python.exe")
	if fileExists(venvW) || fileExists(venvPy) {
		probe := venvPy
		if !fileExists(probe) {
			probe = venvW
		}
		gui := venvW
		windowless := true
		if !fileExists(gui) {
			gui = venvPy
			windowless = false
		}
		cands = append(cands, pythonCandidate{
			probeExe:        probe,
			guiExe:          gui,
			guiIsWindowless: windowless,
		})
	}

	// 2. py.exe -3 (use pyw.exe -3 for GUI launch if present)
	if pyPath, err := exec.LookPath("py.exe"); err == nil {
		gui := pyPath
		windowless := false
		siblingPyW := filepath.Join(filepath.Dir(pyPath), "pyw.exe")
		if fileExists(siblingPyW) {
			gui = siblingPyW
			windowless = true
		} else if pywPath, err := exec.LookPath("pyw.exe"); err == nil {
			gui = pywPath
			windowless = true
		}
		cands = append(cands, pythonCandidate{
			probeExe:        pyPath,
			probePrefixArgs: []string{"-3"},
			guiExe:          gui,
			guiPrefixArgs:   []string{"-3"},
			guiIsWindowless: windowless,
		})
	}

	// 3. python.exe (use pythonw.exe for GUI launch if present)
	if pythonPath, err := exec.LookPath("python.exe"); err == nil {
		gui := pythonPath
		windowless := false
		siblingPythonW := filepath.Join(filepath.Dir(pythonPath), "pythonw.exe")
		if fileExists(siblingPythonW) {
			gui = siblingPythonW
			windowless = true
		}
		cands = append(cands, pythonCandidate{
			probeExe:        pythonPath,
			guiExe:          gui,
			guiIsWindowless: windowless,
		})
	}

	return cands
}

func probePython(cand pythonCandidate, requirePygame bool) bool {
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()

	expr := "import sys"
	if requirePygame {
		expr = "import pygame"
	}

	args := append([]string{}, cand.probePrefixArgs...)
	args = append(args, "-c", expr)

	cmd := exec.CommandContext(ctx, cand.probeExe, args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: createNoWindow}
	return cmd.Run() == nil
}

func tryLaunchPython(exeDir string, requirePygame bool, pyArgs []string) (bool, error) {
	mainPy := filepath.Join(exeDir, "main.py")
	if !fileExists(mainPy) {
		return false, nil
	}

	cands := discoverPythonCandidates(exeDir)
	for _, cand := range cands {
		if !probePython(cand, requirePygame) {
			continue
		}

		args := append([]string{}, cand.guiPrefixArgs...)
		args = append(args, mainPy)
		args = append(args, pyArgs...)

		cmd := exec.Command(cand.guiExe, args...)
		cmd.Dir = exeDir
		if !cand.guiIsWindowless {
			// CREATE_NO_WINDOW suppresses the console box for python.exe fallback while keeping GUI windows visible.
			cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: createNoWindow}
		}

		if err := cmd.Start(); err != nil {
			continue
		}
		if err := cmd.Wait(); err != nil {
			return true, err
		}
		return true, nil
	}

	return false, nil
}
