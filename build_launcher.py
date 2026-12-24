"""Build script for the pure-Go native Windows launcher (SuperPingPongTennis.exe)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
LAUNCHER_DIR = ROOT_DIR / "launcher"
SOURCE_HTML = ROOT_DIR / "super_ping_pong_web.html"
EMBEDDED_HTML = LAUNCHER_DIR / "embedded_web.html"
OUTPUT_EXE = ROOT_DIR / "SuperPingPongTennis.exe"
ICON_ICO = ROOT_DIR / "assets" / "icon.ico"
RC_FILE = LAUNCHER_DIR / "launcher.rc"
SYSO_FILE = LAUNCHER_DIR / "rsrc_windows_amd64.syso"


def run_step(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f"[build_launcher] Executando ({cwd.name}): {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(cwd), env=env, check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compila SuperPingPongTennis.exe a partir do launcher Go com HTML embutido."
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Pular go test (executa apenas cópia do HTML, go vet e go build).",
    )
    args = parser.parse_args(argv)

    if not SOURCE_HTML.is_file():
        print(f"[ERRO] Arquivo HTML não encontrado: {SOURCE_HTML}", file=sys.stderr)
        return 1
    if not LAUNCHER_DIR.is_dir():
        print(f"[ERRO] Diretório launcher/ não encontrado: {LAUNCHER_DIR}", file=sys.stderr)
        return 1

    go_bin = shutil.which("go")
    if not go_bin:
        print(
            "[ERRO] Toolchain Go não encontrado no PATH. Instale Go 1.24+ para compilar o launcher.",
            file=sys.stderr,
        )
        return 1

    print(f"[build_launcher] Sincronizando {SOURCE_HTML.name} -> launcher/{EMBEDDED_HTML.name}")
    shutil.copyfile(SOURCE_HTML, EMBEDDED_HTML)

    windres = shutil.which("x86_64-w64-mingw32-windres")
    if windres and ICON_ICO.is_file():
        RC_FILE.write_text('1 ICON "../assets/icon.ico"\n', encoding="ascii")
        run_step(
            [windres, "-F", "pe-x86-64", "-i", RC_FILE.name, "-o", SYSO_FILE.name],
            cwd=LAUNCHER_DIR,
        )
    else:
        if SYSO_FILE.exists():
            SYSO_FILE.unlink()
        if RC_FILE.exists():
            RC_FILE.unlink()

    if not args.skip_tests:
        run_step([go_bin, "test", "-v", "./..."], cwd=LAUNCHER_DIR)

    win_env = os.environ.copy()
    win_env["CGO_ENABLED"] = "0"
    win_env["GOOS"] = "windows"
    win_env["GOARCH"] = "amd64"

    run_step([go_bin, "vet", "./..."], cwd=LAUNCHER_DIR, env=win_env)
    run_step(
        [
            go_bin,
            "build",
            "-trimpath",
            "-ldflags=-H=windowsgui -s -w",
            "-o",
            f"../{OUTPUT_EXE.name}",
            ".",
        ],
        cwd=LAUNCHER_DIR,
        env=win_env,
    )

    if not OUTPUT_EXE.is_file():
        print(f"[ERRO] Executável esperado não foi gerado: {OUTPUT_EXE}", file=sys.stderr)
        return 1

    size_bytes = OUTPUT_EXE.stat().st_size
    size_mb = size_bytes / (1024 * 1024)
    print(f"[build_launcher] Sucesso: {OUTPUT_EXE} ({size_bytes:,} bytes / {size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
