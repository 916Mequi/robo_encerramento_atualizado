from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

from app.config import settings
from app.core.gcpj import GCPJClient
from app.core.models import JobCancelledError, ProcessLookupResult, ProcessStatus


ProgressCallback = Callable[[int, int, str], None]
ShouldCancelCallback = Callable[[], bool]


@dataclass
class SpreadsheetResult:
    total_linhas: int
    processados: int
    atualizados: int
    pulados: int
    erros: int


class SpreadsheetProcessor:
    def __init__(self, sheet_name: Optional[str] = None) -> None:
        self.sheet_name = sheet_name or settings.default_sheet or None
        self.gcpj_col = column_index_from_string(settings.column_gcpj)
        self.date_col = column_index_from_string(settings.column_data_encerramento)

    @staticmethod
    def _normalize_header(value: object) -> str:
        text = str(value or "").strip().upper()
        text = unicodedata.normalize("NFKD", text)
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
        return " ".join(text.split())

    def _find_header_column(self, sheet, header_name: str, fallback_col: int) -> int:
        target = self._normalize_header(header_name)
        for col_idx in range(1, sheet.max_column + 1):
            cell_value = sheet.cell(row=1, column=col_idx).value
            if self._normalize_header(cell_value) == target:
                return col_idx
        return fallback_col

    def process(
        self,
        input_path: Path,
        output_path: Path,
        progress_callback: Optional[ProgressCallback] = None,
        should_cancel: Optional[ShouldCancelCallback] = None,
    ) -> SpreadsheetResult:
        workbook = load_workbook(input_path)
        sheet = workbook[self.sheet_name] if self.sheet_name and self.sheet_name in workbook.sheetnames else workbook.active

        self.date_col = self._find_header_column(sheet, "DATA DO ENCERRAMENTO", self.date_col)
        self.gcpj_col = self._find_header_column(sheet, "GCPJ", self.gcpj_col)

        rows = []
        for row_index in range(2, sheet.max_row + 1):
            gcpj_raw = sheet.cell(row=row_index, column=self.gcpj_col).value
            if gcpj_raw is None or str(gcpj_raw).strip() == "":
                continue
            rows.append(row_index)

        total = len(rows)
        processed = 0
        updated = 0
        skipped = 0
        erros = 0

        with GCPJClient() as client:
            for position, row_index in enumerate(rows, start=1):
                if should_cancel and should_cancel():
                    raise JobCancelledError("Processamento cancelado pelo usuário.")

                gcpj_value = str(sheet.cell(row=row_index, column=self.gcpj_col).value).strip()
                current_date = sheet.cell(row=row_index, column=self.date_col).value

                if settings.skip_filled_rows and current_date not in (None, ""):
                    skipped += 1
                    processed += 1
                    if progress_callback:
                        progress_callback(position, total, f"Linha {row_index}: pulada (data de encerramento já preenchida).")
                    continue

                try:
                    result = client.consult(gcpj_value)
                    self._apply_result(sheet, row_index, result)

                    if result.status == ProcessStatus.encerrado and result.data_encerramento:
                        updated += 1
                    else:
                        skipped += 1

                    if progress_callback:
                        progress_callback(position, total, f"Linha {row_index}: {result.observacao}")

                except Exception as exc:
                    erros += 1
                    print(f"[PLANILHA] Erro no GCPJ {gcpj_value}: {exc}", flush=True)
                    if progress_callback:
                        progress_callback(position, total, f"Linha {row_index}: ERRO - GCPJ {gcpj_value} pulado, continuando...")

                processed += 1
                workbook.save(output_path)  # salva mesmo quando dá erro

        workbook.save(output_path)
        return SpreadsheetResult(
            total_linhas=total,
            processados=processed,
            atualizados=updated,
            pulados=skipped,
            erros=erros,
        )

    def _apply_result(self, sheet, row_index: int, result: ProcessLookupResult) -> None:
        if result.status == ProcessStatus.encerrado and result.data_encerramento:
            sheet.cell(row=row_index, column=self.date_col).value = result.data_encerramento
