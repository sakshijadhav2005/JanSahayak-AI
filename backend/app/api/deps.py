"""Process-wide services, created once at startup and swapped in tests."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

from app.core.config import Settings
from app.services.retrieval.retriever import Retriever

log = logging.getLogger(__name__)


@dataclass
class Services:
    retriever: Retriever
    llm: Any | None
    vector_index: Any | None
    today: Callable[[], date] = date.today
    ocr: Any | None = None  # page -> lines, when OCR is on and Tesseract is installed


_services: Services | None = None


def build_services(settings: Settings) -> Services:
    llm = vector_index = None
    if settings.llm_enabled:
        from app.services.llm.client import GeminiLLM

        llm = GeminiLLM(settings.llm_api_key, settings.llm_model, timeout_s=settings.llm_timeout_s)
    else:
        log.info("LLM not configured: answers will be extractive (quoted evidence).")
    if settings.vector_backend == "chroma":
        if not (settings.llm_api_key and settings.embedding_model and not settings.embedding_model.startswith("replace")):
            raise RuntimeError("VECTOR_BACKEND=chroma needs LLM_API_KEY and EMBEDDING_MODEL.")
        from app.services.retrieval.vector import ChromaVectorIndex, GeminiEmbedder

        vector_index = ChromaVectorIndex(GeminiEmbedder(settings.llm_api_key, settings.embedding_model, timeout_s=settings.llm_timeout_s),
                                         path=settings.vector_store_path)
    ocr = None
    if settings.ocr_enabled:
        from app.services.sources.pdf_parser import OcrUnavailable, tesseract_ocr

        try:
            ocr = tesseract_ocr(settings.ocr_languages, tessdata_dir=settings.ocr_tessdata_dir, cmd=settings.ocr_tesseract_cmd)
        except OcrUnavailable as e:
            log.error("OCR_ENABLED is set but OCR can't run: %s Scanned pages will be skipped.", e)
    return Services(retriever=Retriever(vector_index), llm=llm, vector_index=vector_index, ocr=ocr)


def set_services(services: Services) -> None:
    global _services
    _services = services


def get_services() -> Services:
    if _services is None:
        raise RuntimeError("Services not initialised")
    return _services
