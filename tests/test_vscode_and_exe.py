"""Stdlib-only verification tests for VS Code config, frozen paths, icons, and .exe launcher."""

from __future__ import annotations

import ast
import importlib
import json
import py_compile
import re
import struct
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


class TestVSCodeConfiguration(unittest.TestCase):
    VSCODE_DIR = ROOT_DIR / ".vscode"

    def _load_json(self, filename: str) -> dict:
        path = self.VSCODE_DIR / filename
        self.assertTrue(path.is_file(), f"Missing VS Code file: {path}")
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw)

    def test_json_files_parse_strictly_and_have_expected_schema(self) -> None:
        launch = self._load_json("launch.json")
        self.assertEqual(launch.get("version"), "0.2.0")
        configs = launch.get("configurations")
        self.assertIsInstance(configs, list)
        self.assertGreaterEqual(len(configs), 4)
        for cfg in configs:
            self.assertEqual(cfg.get("type"), "debugpy")
            self.assertEqual(cfg.get("request"), "launch")
            self.assertEqual(cfg.get("cwd"), "${workspaceFolder}")
            self.assertEqual(cfg.get("console"), "integratedTerminal")
            self.assertTrue(cfg.get("justMyCode"))

        tasks = self._load_json("tasks.json")
        self.assertEqual(tasks.get("version"), "2.0.0")
        task_list = tasks.get("tasks")
        self.assertIsInstance(task_list, list)
        self.assertGreaterEqual(len(task_list), 9)
        default_builds = [
            t for t in task_list if isinstance(t.get("group"), dict) and t["group"].get("kind") == "build" and t["group"].get("isDefault")
        ]
        default_tests = [
            t for t in task_list if isinstance(t.get("group"), dict) and t["group"].get("kind") == "test" and t["group"].get("isDefault")
        ]
        self.assertEqual(len(default_builds), 1, "Expected exactly 1 default build task")
        self.assertEqual(len(default_tests), 1, "Expected exactly 1 default test task")
        bg_tasks = [t for t in task_list if t.get("isBackground") is True]
        self.assertGreaterEqual(len(bg_tasks), 1, "Expected background Simple Browser server task")

        settings = self._load_json("settings.json")
        self.assertIs(settings.get("python.testing.unittestEnabled"), True)
        self.assertIs(settings.get("python.testing.pytestEnabled"), False)
        self.assertEqual(settings.get("files.encoding"), "utf8")
        self.assertEqual(settings.get("files.eol"), "\n")
        self.assertEqual(settings.get("livePreview.defaultPreviewPath"), "/super_ping_pong_web.html")

        extensions = self._load_json("extensions.json")
        recs = extensions.get("recommendations", [])
        for ext_id in ("ms-python.python", "ms-python.debugpy", "ms-vscode.live-server"):
            self.assertIn(ext_id, recs)

    def test_referenced_workspace_files_exist(self) -> None:
        required_files = [
            "main.py",
            "abrir_versao_web.py",
            "SuperPingPongTennis.exe",
            "build_launcher.py",
            "build_exe.py",
            "super_ping_pong_web.html",
            "requirements-minimo.txt",
        ]
        for rel in required_files:
            target = ROOT_DIR / rel
            self.assertTrue(target.is_file(), f"Missing workspace file: {target}")

        # Also validate every ${workspaceFolder}/... reference and script filename in .vscode JSONs.
        ws_pattern = re.compile(r"\$\{workspaceFolder\}/([^\s\"']+)")
        known_scripts = (
            "main.py",
            "abrir_versao_web.py",
            "SuperPingPongTennis.exe",
            "build_launcher.py",
            "build_exe.py",
            "super_ping_pong_web.html",
            "requirements-minimo.txt",
        )
        for fname in ("launch.json", "tasks.json", "settings.json"):
            content = (self.VSCODE_DIR / fname).read_text(encoding="utf-8")
            for match in ws_pattern.findall(content):
                target = ROOT_DIR / match
                self.assertTrue(target.exists(), f"{fname} references missing path: {match}")
            for script in known_scripts:
                if script in content:
                    self.assertTrue(
                        (ROOT_DIR / script).is_file(),
                        f"{fname} references missing file: {script}",
                    )

        settings = self._load_json("settings.json")
        preview_path = settings["livePreview.defaultPreviewPath"].lstrip("/")
        self.assertTrue((ROOT_DIR / preview_path).is_file())


class TestConfigAndWebServer(unittest.TestCase):
    def test_get_base_dir_normal_and_frozen(self) -> None:
        import game.config as config

        self.assertEqual(config.get_base_dir().resolve(), ROOT_DIR.resolve())
        self.assertTrue(config.ASSETS_DIR.is_dir())
        self.assertTrue(config.ICON_ICO_PATH.is_file())
        self.assertTrue(config.ICON_PNG_PATH.is_file())
        self.assertTrue(config.HAND_LANDMARKER_MODEL_PATH.is_file())

        with tempfile.TemporaryDirectory() as tmp:
            meipass_dir = Path(tmp) / "meipass_bundle"
            meipass_dir.mkdir()
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(
                sys, "_MEIPASS", str(meipass_dir), create=True
            ):
                self.assertEqual(config.get_base_dir(), meipass_dir)

            exe_dir = Path(tmp) / "exe_bundle"
            exe_dir.mkdir()
            fake_exe = exe_dir / "SuperPingPongTennis.exe"
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(
                sys, "executable", str(fake_exe)
            ):
                had_meipass = hasattr(sys, "_MEIPASS")
                orig_meipass = getattr(sys, "_MEIPASS", None)
                if had_meipass:
                    delattr(sys, "_MEIPASS")
                try:
                    self.assertEqual(config.get_base_dir(), exe_dir.resolve())
                finally:
                    if had_meipass:
                        setattr(sys, "_MEIPASS", orig_meipass)

    def test_abrir_versao_web_args_and_http_server(self) -> None:
        import abrir_versao_web

        default_args = abrir_versao_web.parse_args([])
        self.assertEqual(default_args.port, 8765)
        self.assertFalse(default_args.no_open)

        custom_args = abrir_versao_web.parse_args(["--port", "9123", "--no-open"])
        self.assertEqual(custom_args.port, 9123)
        self.assertTrue(custom_args.no_open)

        self.assertEqual(abrir_versao_web.get_base_dir().resolve(), ROOT_DIR.resolve())

        srv, port = abrir_versao_web._start_server(0)
        self.assertGreater(port, 0)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{port}/{abrir_versao_web.WEB_FILENAME}"
            with urllib.request.urlopen(url, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                body = resp.read()
            expected = (ROOT_DIR / abrir_versao_web.WEB_FILENAME).read_bytes()
            self.assertEqual(body, expected)
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=2)


class TestIconsAndWindowsExecutable(unittest.TestCase):
    def test_icon_ico_and_icon_png_headers(self) -> None:
        ico_path = ROOT_DIR / "assets" / "icon.ico"
        self.assertTrue(ico_path.is_file(), "assets/icon.ico missing")
        ico_data = ico_path.read_bytes()
        self.assertGreater(len(ico_data), 6)
        self.assertEqual(ico_data[:4], b"\x00\x00\x01\x00")
        reserved, ico_type, count = struct.unpack_from("<HHH", ico_data, 0)
        self.assertEqual(reserved, 0)
        self.assertEqual(ico_type, 1)
        self.assertGreaterEqual(count, 4, f"Expected >=4 icon sizes, got {count}")
        self.assertGreaterEqual(len(ico_data), 6 + count * 16)
        for idx in range(count):
            _, _, _, _, _, _, size_bytes, offset = struct.unpack_from(
                "<BBBBHHII", ico_data, 6 + idx * 16
            )
            self.assertGreater(size_bytes, 0)
            self.assertLessEqual(offset + size_bytes, len(ico_data))

        png_path = ROOT_DIR / "assets" / "icon.png"
        self.assertTrue(png_path.is_file(), "assets/icon.png missing")
        png_data = png_path.read_bytes()
        self.assertTrue(png_data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(png_data[12:16], b"IHDR")
        width, height = struct.unpack_from(">II", png_data, 16)
        self.assertEqual((width, height), (256, 256))

    def test_exe_is_valid_pe32_plus_gui_x86_64(self) -> None:
        exe_path = ROOT_DIR / "SuperPingPongTennis.exe"
        self.assertTrue(exe_path.is_file(), "SuperPingPongTennis.exe missing")
        data = exe_path.read_bytes()
        self.assertGreater(len(data), 1024 * 1024, "Expected .exe size > 1 MB")
        self.assertEqual(data[:2], b"MZ", "Missing DOS MZ header")

        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        self.assertLess(e_lfanew + 24 + 96, len(data))
        self.assertEqual(data[e_lfanew : e_lfanew + 4], b"PE\x00\x00", "Missing PE signature")

        coff_offset = e_lfanew + 4
        machine = struct.unpack_from("<H", data, coff_offset)[0]
        self.assertEqual(machine, 0x8664, f"Expected COFF Machine 0x8664, got {hex(machine)}")

        opt_offset = e_lfanew + 24
        magic = struct.unpack_from("<H", data, opt_offset)[0]
        self.assertEqual(magic, 0x20B, f"Expected Optional Header Magic 0x20b, got {hex(magic)}")

        subsystem = struct.unpack_from("<H", data, opt_offset + 68)[0]
        self.assertEqual(
            subsystem,
            2,
            f"Expected Subsystem 2 (IMAGE_SUBSYSTEM_WINDOWS_GUI), got {subsystem}",
        )

    def test_embedded_web_html_matches_root_byte_for_byte(self) -> None:
        root_html = ROOT_DIR / "super_ping_pong_web.html"
        embedded_html = ROOT_DIR / "launcher" / "embedded_web.html"
        self.assertTrue(root_html.is_file())
        self.assertTrue(embedded_html.is_file())
        self.assertEqual(embedded_html.read_bytes(), root_html.read_bytes())

    def test_windows_launcher_uses_create_no_window_without_hide_window_or_cmd(self) -> None:
        win_go = ROOT_DIR / "launcher" / "win_windows.go"
        self.assertTrue(win_go.is_file())
        src = win_go.read_text(encoding="utf-8")
        self.assertIn("0x08000000", src)
        self.assertNotIn("HideWindow", src)
        self.assertNotIn("cmd.exe", src.lower())
        self.assertNotIn("cmd /c", src.lower())


class TestPythonCompilationAndBuildSpecs(unittest.TestCase):
    def test_all_python_files_compile_cleanly(self) -> None:
        py_files = sorted(
            list(ROOT_DIR.glob("*.py"))
            + list((ROOT_DIR / "game").glob("*.py"))
            + list((ROOT_DIR / "tests").glob("*.py"))
        )
        self.assertGreaterEqual(len(py_files), 10)
        with tempfile.TemporaryDirectory() as tmp_dir:
            for idx, py_file in enumerate(py_files):
                with self.subTest(file=str(py_file.relative_to(ROOT_DIR))):
                    cfile = Path(tmp_dir) / f"compiled_{idx}.pyc"
                    py_compile.compile(str(py_file), cfile=str(cfile), doraise=True)

    def test_spec_and_build_scripts_valid(self) -> None:
        spec_path = ROOT_DIR / "SuperPingPongTennis.spec"
        self.assertTrue(spec_path.is_file())
        spec_text = spec_path.read_text(encoding="utf-8")
        ast.parse(spec_text, filename=str(spec_path))
        self.assertIn("assets/icon.ico", spec_text)
        self.assertIn("super_ping_pong_web.html", spec_text)

        build_exe = importlib.import_module("build_exe")
        args = build_exe.parse_args(["--replace-main"])
        self.assertTrue(args.replace_main)


if __name__ == "__main__":
    unittest.main(verbosity=2)
