import os
import sys
import json
import time
import ctypes
import multiprocessing
from pathlib import Path
from io import BytesIO
from google import genai
from google.genai import types
from PIL import Image
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
)
from PyQt6.QtGui import QPixmap, QFont
from PyQt6.QtCore import Qt


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def _load_api_key() -> str:
    key_path = get_base_dir() / "config" / "api_keys.json"
    if not key_path.exists():
        return ""
    try:
        data = json.loads(key_path.read_text(encoding="utf-8"))
        return data.get("gemini_api_key", "")
    except Exception:
        return ""


class ImageViewerWindow(QMainWindow):
    def __init__(self, image_path: str, prompt_text: str):
        super().__init__()
        self.image_path = image_path
        self.setWindowTitle("Q.E.L.T.E.X // VISUAL SYNTHESIS MATRIX")
        self.resize(960, 680)
        self.setStyleSheet(
            """
            QMainWindow {
                background-color: #0b111e;
                border: 1px solid #00ffcc;
            }
            QLabel {
                color: #00ffcc;
                font-family: Consolas;
            }
            QPushButton {
                background-color: #050505;
                color: #00ff55;
                border: 1px solid #00ff55;
                padding: 8px 16px;
                font-family: Consolas;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #00ff55;
                color: #050505;
            }
            """
        )

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header = QLabel(f"PROMPT // {prompt_text[:110]}")
        header.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
        header.setStyleSheet("color: #00bfff;")
        layout.addWidget(header)

        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet(
            "background-color: #050505; border: 1px solid #00bfff; padding: 6px;"
        )
        pixmap = QPixmap(self.image_path)
        scaled = pixmap.scaled(
            900,
            520,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.image_label.setPixmap(scaled)
        layout.addWidget(self.image_label, stretch=1)

        btn_layout = QHBoxLayout()
        btn_wallpaper = QPushButton("SET AS WALLPAPER")
        btn_wallpaper.clicked.connect(self.set_wallpaper)
        btn_folder = QPushButton("OPEN FILE")
        btn_folder.clicked.connect(self.open_file)
        btn_close = QPushButton("CLOSE HUD")
        btn_close.clicked.connect(self.close)

        btn_layout.addWidget(btn_wallpaper)
        btn_layout.addWidget(btn_folder)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_close)
        layout.addLayout(btn_layout)

    def set_wallpaper(self):
        abs_path = str(Path(self.image_path).resolve())
        ctypes.windll.user32.SystemParametersInfoW(20, 0, abs_path, 3)

    def open_file(self):
        os.startfile(str(Path(self.image_path).resolve()))


def _launch_viewer_process(image_path: str, prompt_text: str):
    app = QApplication.instance() or QApplication(sys.argv)
    window = ImageViewerWindow(image_path, prompt_text)
    window.show()
    sys.exit(app.exec())


def _write_terminal(player, text: str):
    if player and hasattr(player, "_win") and hasattr(player._win, "qeltex_terminal_stream"):
        player._win.qeltex_terminal_stream.write_output(text)


def _write_log(player, text: str):
    if player and hasattr(player, "write_log"):
        player.write_log(text)


def _set_error(player, text: str):
    if player and hasattr(player, "set_error_text"):
        player.set_error_text(text)


def generate_image(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    prompt = str(params.get("prompt", "")).strip()
    aspect_ratio = str(params.get("aspect_ratio", "16:9")).strip()
    set_as_wallpaper = bool(params.get("set_as_wallpaper", False))

    if not prompt:
        return "No image description was provided."

    if aspect_ratio not in ("1:1", "3:4", "4:3", "9:16", "16:9"):
        aspect_ratio = "16:9"

    api_key = _load_api_key()
    if not api_key:
        _set_error(player, "Missing gemini_api_key in config/api_keys.json")
        return "API key is missing in config/api_keys.json."

    _write_terminal(player, f"[VISUAL SYNTHESIS] Generating image: {prompt}")
    _write_log(player, f"Synthesizing visual: {prompt}")

    models_to_try = [
        "gemini-3.1-flash-lite-image",
        "gemini-2.5-flash-image",
        "gemini-2.0-flash-preview-image-generation",
    ]

    try:
        client = genai.Client(api_key=api_key)
        img_bytes = None
        last_error = None

        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=f"Generate a high-quality image ({aspect_ratio} aspect ratio): {prompt}",
                    config=types.GenerateContentConfig(
                        response_modalities=["IMAGE"],
                    ),
                )
                if response.candidates:
                    for part in response.candidates[0].content.parts:
                        if part.inline_data and part.inline_data.data:
                            img_bytes = part.inline_data.data
                            break
                if img_bytes:
                    _write_terminal(player, f"[VISUAL SYNTHESIS] Rendered via {model_name}")
                    break
            except Exception as model_err:
                last_error = model_err
                continue

        if not img_bytes:
            err_detail = str(last_error) if last_error else "No image data returned."
            _set_error(player, f"Image generation failed: {err_detail}")
            _write_terminal(player, f"[ERROR] Visual synthesis failed: {err_detail}")
            return f"Failed to generate image: {err_detail}"

        out_dir = get_base_dir() / "generated_images"
        out_dir.mkdir(parents=True, exist_ok=True)
        filename = f"qeltex_img_{int(time.time())}.png"
        out_path = out_dir / filename

        image = Image.open(BytesIO(img_bytes))
        image.save(out_path, format="PNG")

        if set_as_wallpaper:
            ctypes.windll.user32.SystemParametersInfoW(20, 0, str(out_path.resolve()), 3)
            _write_terminal(player, f"[DESKTOP] Wallpaper updated: {out_path.name}")

        _write_terminal(player, f"[VISUAL SYNTHESIS] Saved to {out_path}")

        proc = multiprocessing.Process(
            target=_launch_viewer_process,
            args=(str(out_path), prompt),
            daemon=True,
        )
        proc.start()

        if set_as_wallpaper:
            return "Image generated, displayed on screen, and applied as desktop wallpaper."
        return "Image generated and displayed on screen."

    except Exception as e:
        err_msg = str(e)
        _set_error(player, f"Image generation failed: {err_msg}")
        _write_terminal(player, f"[ERROR] Visual synthesis failed: {err_msg}")
        return f"Failed to generate image: {err_msg}"