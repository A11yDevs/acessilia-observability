"""Inicia a central de leitura no ambiente local deste workspace."""
import os
import sys
from getpass import getpass
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path[:0] = [str(root), str(root / "src")]

import uvicorn
from frontend.central import app


def main():
    core = "https://www.acessilia3.inf.ufg.br"
    toolbox = core + "/toolbox"
    if not sys.stdin.isatty():
        raise SystemExit("Execute em um terminal interativo do PowerShell.")
    while True:
        token = getpass(f"Token de leitura para {core} (entrada oculta) > ").strip()
        if token and token.isascii() and token.isprintable() and " " not in token and not token.startswith(("OBSERVABILITY_API_TOKEN=", "http://", "https://")):
            break
        print("Cole somente o valor do token, sem o nome da variável nem o prefixo Bearer.")
    os.environ["ACESSILIA_CORE_URL"] = core
    os.environ["ACESSILIA_TOOLBOX_URL"] = toolbox
    os.environ["ACESSILIA_OBSERVABILITY_TOKEN"] = token
    uvicorn.run(app, host="127.0.0.1", port=8023)


if __name__ == "__main__":
    main()
