"""Configuração de log compartilhada: terminal e arquivos em logs/."""

import logging

from src.config import LOGS

FORMATO = logging.Formatter("%(asctime)s %(levelname)s %(name)s | %(message)s")


def configurar_logs() -> None:
    raiz = logging.getLogger()
    if raiz.handlers:  # já configurado por quem chamou, como o main.py
        return
    LOGS.mkdir(exist_ok=True)

    # Tudo vai para o terminal e para pipeline.log; "qualidade" também tem arquivo próprio.
    destinos = [
        (raiz, logging.StreamHandler()),
        (raiz, logging.FileHandler(LOGS / "pipeline.log", encoding="utf-8")),
        (
            logging.getLogger("qualidade"),
            logging.FileHandler(LOGS / "qualidade.log", encoding="utf-8"),
        ),
    ]
    for logger, handler in destinos:
        handler.setFormatter(FORMATO)
        logger.addHandler(handler)
    raiz.setLevel(logging.INFO)


def relatar(log: logging.Logger, resultados: dict[str, bool]) -> None:
    """Mostra o resultado de cada verificação e interrompe se alguma falhou."""
    for descricao, ok in resultados.items():
        log.log(logging.INFO if ok else logging.ERROR, "[%s] %s", "OK" if ok else "FALHOU", descricao)
    if not all(resultados.values()):
        raise RuntimeError(f"{list(resultados.values()).count(False)} verificação(ões) falharam")
