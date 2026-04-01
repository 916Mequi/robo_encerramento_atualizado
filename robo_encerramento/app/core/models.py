from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class JobStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class ProcessStatus(str, Enum):
    ativo = "ATIVO"
    encerrado = "ENCERRADO"
    nao_identificado = "NAO_IDENTIFICADO"


@dataclass
class ProcessLookupResult:
    gcpj: str
    status: ProcessStatus
    data_encerramento: Optional[str] = None
    observacao: str = ""


class JobCancelledError(Exception):
    pass
