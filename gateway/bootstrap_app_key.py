"""Cria (idempotente) a virtual key que o serviço app usa para falar com o gateway.

Roda uma vez na subida, como serviço `gateway-init` do compose, depois que o
gateway fica saudável e antes do app subir. Sem passo manual: a chave tem valor
fixo (GATEWAY_API_KEY no .env), então o app já a conhece pelo ambiente.

Por que não a master key: a master key administra o gateway (cria/apaga chaves,
muda orçamentos). O app só precisa chamar as capacidades lógicas — ver
docs/adr/0003-governanca-chaves.md.
"""
import json
import os
import sys
import urllib.error
import urllib.request

GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://gateway:4000")
MASTER_KEY = os.environ["GATEWAY_MASTER_KEY"]
APP_KEY = os.environ["GATEWAY_API_KEY"]

# Só as capacidades lógicas e seus destinos de fallback (model_name do
# gateway/config.yaml). Nenhum endpoint administrativo.
CAPABILITIES = ["helpdesk-classify", "helpdesk-suggest", "helpdesk-topics", "helpdesk-extract"]
MODELS = CAPABILITIES + [f"{c}-fallback" for c in CAPABILITIES] + [
    f"{c}-weak" for c in CAPABILITIES if c != "helpdesk-extract"
]


def request(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(
        GATEWAY_URL + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {MASTER_KEY}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, {"error": exc.read().decode(errors="replace")}


def main() -> int:
    if APP_KEY == MASTER_KEY:
        print("GATEWAY_API_KEY não pode ser a master key do gateway", file=sys.stderr)
        return 1

    status, _ = request("GET", f"/key/info?key={APP_KEY}")
    if status == 200:
        print("virtual key do app já existe (helpdesk-app)")
        return 0

    status, body = request("POST", "/key/generate", {
        "key": APP_KEY,
        "key_alias": "helpdesk-app",
        "models": MODELS,
        "metadata": {"owner": "servico app do helpdesk"},
    })
    if status != 200:
        print(f"falha ao criar a virtual key do app: {status} {body}", file=sys.stderr)
        return 1
    print("virtual key do app criada (helpdesk-app)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
