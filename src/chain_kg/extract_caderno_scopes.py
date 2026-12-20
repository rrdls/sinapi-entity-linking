"""Extract caderno introduction/scope text from SINAPI technical PDFs."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any


DEFAULT_PDF_DIR = Path("src/sinapi_extract_taxonomy_deprecated/cadernos_tecnicos/pdfs")
DEFAULT_OUTPUT = Path("src/chain_kg/generated/caderno_scopes.json")


SECTION_RE = re.compile(
    r"^\s*(?:[IVXLCDM]+|\d+)\.?\s+[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ][A-ZÁÀÂÃÉÊÍÓÔÕÚÇ\s/,-]+$"
)
INTRO_HEADING_RE = re.compile(
    r"^\s*(?:(?:[IVXLCDM]+|\d+)\.?\s*)?INTRODUÇÃO\s*$",
    flags=re.IGNORECASE,
)


def _run_pdftotext(pdf_path: Path) -> str:
    result = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def _normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _clean_line(line: str, caderno_title: str) -> str:
    line = line.strip()
    if not line:
        return ""
    if line == "\f":
        return ""
    if "CADERNO TÉCNICO DE COMPOSIÇÕES SINAPI" in line:
        return ""
    if caderno_title and caderno_title in line:
        return ""
    if re.fullmatch(r"\d+", line):
        return ""
    if re.search(r"\s+\d+\s*$", line) and line.upper() == line:
        return ""
    return line


def _caderno_title_from_pdf_stem(stem: str) -> str:
    return stem.removeprefix("SINAPI-CT-").replace("-", " ").upper()


def extract_introduction(text: str, *, caderno_title: str) -> tuple[str, str]:
    lines = text.splitlines()
    start_idx: int | None = None
    for idx, line in enumerate(lines):
        if "." * 5 in line:
            continue
        if INTRO_HEADING_RE.match(line.strip()):
            start_idx = idx + 1
            break
    if start_idx is None:
        return "", "missing_introduction"

    collected: list[str] = []
    for line in lines[start_idx:]:
        stripped = line.strip()
        if re.search(r"\bNORMA\b|\bLEGISLAÇÃO\b", stripped, flags=re.IGNORECASE):
            break
        if collected and SECTION_RE.match(stripped):
            break
        cleaned = _clean_line(line, caderno_title)
        if cleaned:
            collected.append(cleaned)

    introduction = "\n".join(collected).strip()
    if not introduction:
        return "", "empty_introduction"
    return introduction, "ok"


def build_initial_scope(introduction: str) -> str:
    """Create a conservative first-pass scope from the raw introduction."""
    if not introduction:
        return ""

    selected: list[str] = []
    started = False
    stop_markers = (
        "no processo de aferição",
        "a criação deste grupo",
        "a criação deste caderno",
        "para melhor conhecimento",
        "é recomendável a leitura",
        "o presente caderno",
        "este caderno foi elaborado",
    )

    for raw_line in introduction.splitlines():
        line = _normalize_space(raw_line)
        if not line:
            continue
        lower = line.lower()
        if started and any(marker in lower for marker in stop_markers):
            break
        if (
            "foram aferidas" in lower
            or "composições para" in lower
            or "composições de" in lower
            or "grupo de" in lower
            or "apresenta o grupo" in lower
            or "caderno" in lower and ("contempla" in lower or "apresenta" in lower)
            or re.match(r"^[-•]\s+", line)
        ):
            selected.append(line)
            started = True
            continue
        if started:
            selected.append(line)
            continue

    if not selected:
        paragraphs = [
            _normalize_space(part)
            for part in re.split(r"\n\s*\n", introduction)
            if _normalize_space(part)
        ]
        if paragraphs:
            selected.append(paragraphs[0])

    return _normalize_space(" ".join(selected))


def extract_pdf(pdf_path: Path) -> dict[str, Any]:
    caderno = pdf_path.stem
    caderno_title = _caderno_title_from_pdf_stem(caderno)
    try:
        text = _run_pdftotext(pdf_path)
        introduction, status = extract_introduction(text, caderno_title=caderno_title)
    except Exception as exc:
        return {
            "caderno": caderno,
            "pdf_path": str(pdf_path),
            "status": "error",
            "error": str(exc),
            "introducao_bruta": "",
            "escopo_caderno": "",
        }

    return {
        "caderno": caderno,
        "pdf_path": str(pdf_path),
        "status": status,
        "introducao_bruta": introduction,
        "escopo_caderno": build_initial_scope(introduction),
    }


def extract_all(pdf_dir: Path) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for pdf_path in sorted(pdf_dir.glob("SINAPI-CT-*.pdf")):
        entry = extract_pdf(pdf_path)
        entries[entry["caderno"]] = entry
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract SINAPI caderno introduction/scope text")
    parser.add_argument("--pdf-dir", type=Path, default=DEFAULT_PDF_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    entries = extract_all(args.pdf_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    ok = sum(1 for entry in entries.values() if entry["status"] == "ok")
    print(f"Extracted {ok}/{len(entries)} introductions to {args.output}")


if __name__ == "__main__":
    main()
