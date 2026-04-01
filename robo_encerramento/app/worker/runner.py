from __future__ import annotations

import queue
import shutil
import threading
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.config import OUTPUT_DIR
from app.core import db
from app.core.models import JobCancelledError, JobStatus
from app.core.planilha import SpreadsheetProcessor


class JobRunner:
    def __init__(self) -> None:
        self._queue: queue.Queue[str] = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._queue.put("__STOP__")
        if self._thread:
            self._thread.join(timeout=5)

    def enqueue(self, job_id: str) -> None:
        self._queue.put(job_id)

    def cancel(self, job_id: str) -> bool:
        return db.request_cancel(job_id)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            job_id = self._queue.get()
            if job_id == "__STOP__":
                break
            try:
                self._run_job(job_id)
            finally:
                self._queue.task_done()

    def _run_job(self, job_id: str) -> None:
        job = db.get_job(job_id)
        if not job:
            return

        if db.is_cancel_requested(job_id):
            db.update_job(
                job_id,
                status=JobStatus.cancelled.value,
                finished_at=datetime.utcnow().isoformat(),
                message="Job cancelado antes do início do processamento.",
            )
            return

        input_path = Path(job["input_path"])
        output_path = OUTPUT_DIR / f"{input_path.stem}_processado{input_path.suffix}"
        shutil.copyfile(input_path, output_path)

        db.update_job(
            job_id,
            status=JobStatus.running.value,
            started_at=datetime.utcnow().isoformat(),
            output_path=str(output_path),
            message="Iniciando processamento...",
            error="",
        )

        processor = SpreadsheetProcessor()

        def on_progress(current: int, total: int, message: str) -> None:
            db.update_job(
                job_id,
                progress_current=current,
                progress_total=total,
                message=message,
            )

        def should_cancel() -> bool:
            return db.is_cancel_requested(job_id)

        try:
            result = processor.process(
                input_path=input_path,
                output_path=output_path,
                progress_callback=on_progress,
                should_cancel=should_cancel,
            )
            db.update_job(
                job_id,
                status=JobStatus.completed.value,
                finished_at=datetime.utcnow().isoformat(),
                progress_current=result.processados,
                progress_total=result.total_linhas,
                message=(
                    f"Concluído. Linhas processadas: {result.processados}. "
                    f"Atualizadas: {result.atualizados}. Puladas: {result.pulados}."
                ),
            )
        except JobCancelledError:
            db.update_job(
                job_id,
                status=JobStatus.cancelled.value,
                finished_at=datetime.utcnow().isoformat(),
                message="Processamento cancelado pelo usuário.",
            )
        except Exception as exc:
            traceback_text = traceback.format_exc()
            error_text = f"{type(exc).__name__}: {exc}".strip()

            print("\n[JOB ERROR]")
            print(traceback_text, flush=True)

            db.update_job(
                job_id,
                status=JobStatus.failed.value,
                finished_at=datetime.utcnow().isoformat(),
                message="Falha no processamento.",
                error=error_text if error_text != ":" else traceback_text.splitlines()[-1],
            )
