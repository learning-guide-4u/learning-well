"""Compares texts by their meaning, with a small model that runs on this computer.

It turns a text into 384 numbers. Texts about the same thing get similar numbers, also if they use
other words. The model is downloaded once, with the command get-model. After that, nothing here
uses the network, and without the model Lumi searches by words only.
"""

import logging
import os
from collections.abc import Sequence
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np

from app.core.errors import LumiError
from app.repositories.index import VECTOR_SIZE, Vectors

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_VERSION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
"""Exactly this version, so that nobody can change the file later."""
FILES = ("*.json", "vocab.txt", "model.safetensors", "1_Pooling/*")

logger = logging.getLogger(__name__)


class Meaning:
    def __init__(self, home: Path) -> None:
        self.folder = home / "models" / "all-MiniLM-L6-v2"
        self._model: Any = None
        self._lock = Lock()
        self._is_broken = False

    @property
    def is_ready(self) -> bool:
        return not self._is_broken and (self.folder / "model.safetensors").exists()

    def read(self, texts: Sequence[str]) -> Vectors | None:
        """Return one row of numbers for each text, or nothing if the model is not there."""
        if not self.is_ready:
            return None
        if not texts:
            return np.empty((0, VECTOR_SIZE), dtype=np.float32)
        with self._lock:  # It uses all processors already, so a second text waits.
            try:
                if self._model is None:
                    self._model = self._load()
                found: Vectors = self._model.encode(
                    list(texts), batch_size=32, normalize_embeddings=True, show_progress_bar=False
                )
            except Exception:
                # Such as a file that is only half there. Searching by words still works.
                logger.exception("The model for the meaning cannot be used. Run get-model again")
                self._is_broken = True
                return None
        return found.astype(np.float32)

    def _load(self) -> Any:
        """Loading takes some seconds, so it happens only when it is needed."""
        os.environ["HF_HUB_OFFLINE"] = "1"  # The library must never look for news in the internet.
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(str(self.folder), device="cpu", local_files_only=True)

    def download(self) -> None:
        """Get the model from huggingface.co. Only the user starts this, with a command."""
        from huggingface_hub import snapshot_download

        try:
            snapshot_download(
                MODEL,
                revision=MODEL_VERSION,
                local_dir=self.folder,
                allow_patterns=[*FILES],
                ignore_patterns=["onnx/*", "openvino/*", "data_config.json"],
            )
        except Exception as error:
            raise LumiError(
                f"The model could not be downloaded ({type(error).__name__}). Lumi works without "
                "it, but searches by words only. Try again when the internet works."
            ) from error
