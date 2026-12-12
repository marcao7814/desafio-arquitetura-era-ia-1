from collections.abc import Iterator
from typing import Protocol


class CompletionGateway(Protocol):
    """Abstração que as features dependem para pedir uma capacidade de IA.

    Nenhuma feature conhece o provider, o modelo físico ou o formato da API
    por trás da capacidade — só o nome lógico (ver app/helpdesk/config.py).

    Erros fazem parte do contrato, com exceções da biblioteca padrão para que
    nenhuma feature dependa do SDK do adapter:
    - TimeoutError: a capacidade não respondeu a tempo;
    - ConnectionError: a capacidade não pôde ser servida (gateway recusou ou
      esgotou tentativas e fallbacks, ou está inacessível).
    Em `stream`, qualquer um dos dois pode surgir no meio da iteração.
    """

    def complete(self, capability: str, task: str, content: str) -> str:
        ...

    def stream(self, capability: str, task: str, content: str) -> Iterator[str]:
        ...
