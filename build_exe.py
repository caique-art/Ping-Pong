"""Compila o executável Python standalone (--onefile --windowed) via PyInstaller."""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parent
SPEC_PATH = ROOT_DIR / "SuperPingPongTennis.spec"
DEFAULT_DIST_EXE = ROOT_DIR / "dist" / "SuperPingPongTennis_Python.exe"
MAIN_EXE_PATH = ROOT_DIR / "SuperPingPongTennis.exe"


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compila SuperPingPongTennis_Python.exe usando PyInstaller."
    )
    parser.add_argument(
        "--replace-main",
        action="store_true",
        help="Copia dist/SuperPingPongTennis_Python.exe para SuperPingPongTennis.exe na raiz.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)

    if importlib.util.find_spec("PyInstaller") is None:
        print("[ERRO] O pacote PyInstaller não está instalado neste ambiente Python.")
        print("Para instalar, execute:")
        print("  python -m pip install pyinstaller")
        print("Dica: se quiser apenas gerar o launcher leve em Go, use: python build_launcher.py")
        return 1

    if not SPEC_PATH.exists():
        print(f"[ERRO] Arquivo spec não encontrado: {SPEC_PATH}")
        return 1

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--clean",
        "--noconfirm",
        str(SPEC_PATH.name),
    ]
    print(f"Executando: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=str(ROOT_DIR))
    if result.returncode != 0:
        print(f"[ERRO] PyInstaller falhou com código {result.returncode}.")
        return result.returncode

    built_path = DEFAULT_DIST_EXE
    if not built_path.exists():
        alt_path = ROOT_DIR / "dist" / "SuperPingPongTennis_Python"
        if alt_path.exists():
            built_path = alt_path

    if args.replace_main:
        if not DEFAULT_DIST_EXE.exists():
            print(
                f"[ERRO] Executável Windows esperado não encontrado para substituição: {DEFAULT_DIST_EXE}"
            )
            return 1
        shutil.copy2(DEFAULT_DIST_EXE, MAIN_EXE_PATH)
        print(f"[OK] Executável principal atualizado em: {MAIN_EXE_PATH}")
    else:
        print(f"[OK] Build concluído em: {built_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
