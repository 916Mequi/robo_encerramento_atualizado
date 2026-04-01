from __future__ import annotations

import re
from typing import Optional

DATA_REGEX = re.compile(r"Processo\s+Encerrado:.*?\bem\s+(\d{2}/\d{2}/\d{4})", re.IGNORECASE | re.DOTALL)


def extrair_data_encerramento(texto: str) -> Optional[str]:
    match = DATA_REGEX.search(texto)
    return match.group(1) if match else None
