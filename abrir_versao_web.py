"""Servidor local leve (100% biblioteca padrão) para abrir a Versão Web + Webcam no navegador."""

from __future__ import annotations

import argparse
import functools
import http.server
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Optional

WEB_FILENAME = "super_ping_pong_web.html"


def get_base_dir() -> Path:
    """Resolve directory containing super_ping_pong_web.html in source or frozen builds."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / WEB_FILENAME).exists():
            return exe_dir
        if hasattr(sys, "_MEIPASS"):
            return Path(sys._MEIPASS)  # type: ignore[attr-defined]
        return exe_dir
    return Path(__file__).resolve().parent


BASE_DIR = get_base_dir()

_bg_server: Optional[http.server.ThreadingHTTPServer] = None
_bg_url: Optional[str] = None


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


def _start_server(preferred_port: int = 8765) -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = functools.partial(_QuietHandler, directory=str(BASE_DIR))
    for port in (preferred_port, 0):
        try:
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
            srv.daemon_threads = True
            actual_port = srv.server_address[1]
            return srv, actual_port
        except OSError:
            continue
    # Fallback bind on ephemeral port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.daemon_threads = True
    return srv, port


def launch_web_in_background(open_browser: bool = True) -> str:
    """Start local HTTP server in daemon thread (if not already running) and open browser."""
    global _bg_server, _bg_url
    if _bg_server is not None and _bg_url is not None:
        if open_browser:
            webbrowser.open(_bg_url)
        return _bg_url

    srv, port = _start_server()
    _bg_server = srv
    _bg_url = f"http://127.0.0.1:{port}/{WEB_FILENAME}"

    t = threading.Thread(target=srv.serve_forever, name="WebEditionServer", daemon=True)
    t.start()

    if open_browser:
        webbrowser.open(_bg_url)
    return _bg_url


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Servidor local para abrir a Versão Web do Super Ping-Pong Tennis."
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Porta preferencial do servidor local (padrão: 8765; use 0 para porta automática).",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Não abrir o navegador externo automaticamente (ideal para Simple Browser do VS Code).",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    html_path = BASE_DIR / WEB_FILENAME
    if not html_path.exists():
        print(f"[ERRO] Arquivo não encontrado: {html_path}", flush=True)
        return 1

    srv, port = _start_server(preferred_port=args.port)
    url = f"http://127.0.0.1:{port}/{WEB_FILENAME}"
    t = threading.Thread(target=srv.serve_forever, name="WebEditionServer", daemon=True)
    t.start()

    print("============================================================", flush=True)
    print("  Super Ping-Pong Tennis - Versão Web (Teclado/Mouse/Webcam)", flush=True)
    print("============================================================", flush=True)
    print(f"URL: {url}", flush=True)
    if args.no_open:
        print(
            "Modo --no-open ativo (navegador externo não será aberto).",
            flush=True,
        )
        print(
            f"Dica VS Code Simple Browser: Ctrl+Shift+P -> 'Simple Browser: Show' -> {url}",
            flush=True,
        )
    else:
        print(f"Abrindo no navegador: {url}", flush=True)
        webbrowser.open(url)
    print("Mantenha esta janela aberta enquanto joga com a Webcam.", flush=True)
    print("Para encerrar o servidor local, aperte Ctrl+C.", flush=True)

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nEncerrando servidor local...", flush=True)
    finally:
        srv.shutdown()
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
