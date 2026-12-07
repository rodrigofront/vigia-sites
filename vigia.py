#!/usr/bin/env python3
"""Vigia dos sites do Rodrigo, a correr FORA da VPS (GitHub Actions).

Porque existe (07/12/2026): a vigia que ja existia na VPS (hub/health-alert.py)
olha para seis servicos internos do hub e para nenhum site, e corre dentro da
maquina que vigia. No dia 07/12 o disco encheu, os sites cairam, e nenhum
alerta saiu. Esta vigia vive noutro sitio e olha de fora, pela porta da rua.

Regra de decisao, de proposito simples:
  EM BAIXO = nao responde (timeout, ligacao recusada, DNS) ou devolve 5xx.
  VIVO     = qualquer outra resposta HTTP (200, 302, 403, 404).
Um 404 ou um 403 querem dizer que o servidor esta de pe e respondeu. Listar
codigos esperados site a site so cria falsos alarmes. Um 500 e avaria a serio:
foi exactamente o que a demonstracao deu a 07/12 sem ninguem saber.

Avisa por MUDANCA DE ESTADO, nunca de 5 em 5 minutos: o alerta que se repete
deixa de se ler. Estado guardado em estado.json, no proprio repositorio, o que
de caminho da um historico dos incidentes.
"""
import json
import os
import hashlib
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

AQUI = Path(__file__).parent
SITES = AQUI / "sites.json"
ESTADO = AQUI / "estado.json"

TIMEOUT = 20          # segundos por tentativa
TENTATIVAS = 2        # duas falhas seguidas antes de declarar em baixo
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
CHAT = os.environ.get("TELEGRAM_CHAT", "")
TESTE = "--teste" in sys.argv


def sondar(url: str):
    """-> (vivo: bool, detalhe: str). Segue redireccoes."""
    ultimo = "sem resposta"
    for tentativa in range(TENTATIVAS):
        pedido = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(pedido, timeout=TIMEOUT) as r:
                return True, str(r.status)
        except urllib.error.HTTPError as e:
            # O servidor respondeu. So 5xx conta como avaria.
            if 500 <= e.code < 600:
                ultimo = f"erro {e.code} do servidor"
                continue
            return True, str(e.code)
        except urllib.error.URLError as e:
            ultimo = f"nao responde ({e.reason})"
        except ssl.SSLError as e:
            ultimo = f"problema de certificado ({e})"
        except Exception as e:                      # noqa: BLE001
            ultimo = f"falhou ({type(e).__name__})"
    return False, ultimo


def telegram(texto: str) -> bool:
    """Manda para o Telegram, com 3 tentativas.

    A API do Telegram recusa de vez em quando uma ligacao vinda dos servidores
    do GitHub ("Connection reset by peer", visto a 07/12/2026 na segunda corrida
    do dia). Uma tentativa unica perdia o aviso em silencio, que e a pior avaria
    possivel num vigia.
    """
    if TESTE or not TOKEN or not CHAT:
        print("[sem envio]", texto)
        return False
    dados = urllib.parse.urlencode({
        "chat_id": CHAT,
        "text": texto,
        "disable_web_page_preview": "true",
    }).encode()
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    for tentativa in range(1, 4):
        try:
            with urllib.request.urlopen(url, data=dados, timeout=20) as r:
                corpo = json.loads(r.read().decode())
                # Imprime o id que o TELEGRAM devolveu, nao um "enviado" escrito
                # por nos: so a resposta da API prova que a mensagem entrou.
                mid = corpo.get("result", {}).get("message_id")
                print(f"Telegram aceitou: message_id={mid}, ok={corpo.get('ok')}")
                return bool(corpo.get("ok"))
        except Exception as e:                      # noqa: BLE001
            print(f"Telegram falhou (tentativa {tentativa}/3): "
                  f"{type(e).__name__}: {e}", file=sys.stderr)
            if tentativa < 3:
                time.sleep(5 * tentativa)
    return False


def abrir_issue(titulo: str, corpo: str) -> bool:
    """Segunda via: se o Telegram falhar as tres vezes, abre uma issue no repo.

    O GitHub notifica o dono por email e pela app, o que da um canal que nao
    depende do Telegram nem da VPS. Um aviso perdido vale menos que um aviso
    chato.
    """
    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not token or not repo:
        print("[sem issue] falta GITHUB_TOKEN ou GITHUB_REPOSITORY")
        return False
    pedido = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/issues",
        data=json.dumps({"title": titulo, "body": corpo}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "vigia-sites",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:
            numero = json.loads(r.read().decode()).get("number")
            print(f"Issue aberta: #{numero}")
            return True
    except Exception as e:                          # noqa: BLE001
        print(f"ERRO a abrir issue: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def avisar(titulo: str, texto: str) -> None:
    """Telegram primeiro; se falhar de todo, issue no GitHub."""
    if not telegram(texto):
        abrir_issue(titulo, texto)


def main() -> int:
    sites = json.loads(SITES.read_text(encoding="utf-8"))["sites"]
    # A lista a serio vive no segredo SITES e nao no ficheiro: o repositorio
    # e publico (Actions sem limite de minutos) e nao deve publicar enderecos
    # nem a carteira de clientes de ninguem. Sem o segredo, corre o exemplo.
    extra = os.environ.get("SITES", os.environ.get("SITES_EXTRA", "")).strip()
    if extra:
        try:
            # O segredo substitui a lista de exemplo: a lista a serio nunca
            # vive no repositorio, que e publico.
            sites = [dict(s, privado=True) for s in json.loads(extra)]
        except json.JSONDecodeError:
            print("AVISO: SITES_EXTRA nao e JSON valido, ignorado.", file=sys.stderr)
    antes = {}
    if ESTADO.exists():
        try:
            antes = json.loads(ESTADO.read_text(encoding="utf-8")).get("sites", {})
        except json.JSONDecodeError:
            antes = {}

    agora, cairam, voltaram = {}, [], []
    for s in sites:
        vivo, detalhe = sondar(s["url"])
        # O estado.json vai a commit num repositorio PUBLICO. Dos sites que
        # vem do segredo SITES_EXTRA nao se escreve endereco nem nome: so a
        # chave opaca e se esta vivo. O nome real existe so em memoria, para o
        # alerta do Telegram.
        if s.get("privado"):
            chave = "interno-" + hashlib.sha256(
                s["url"].encode()).hexdigest()[:10]
            publico = "serviço interno"
        else:
            chave, publico = s["url"], s["nome"]
        agora[chave] = {"vivo": vivo, "detalhe": detalhe, "nome": publico}
        estava = antes.get(chave, {}).get("vivo", True)
        if estava and not vivo:
            cairam.append((s["nome"], s["url"], detalhe))
        elif not estava and vivo:
            voltaram.append((s["nome"], s["url"]))
        print(f"{'OK ' if vivo else 'BAIXO'} {detalhe:>28}  {s['nome']}")

    if cairam:
        linhas = ["\U0001F534 Sites em baixo:", ""]
        linhas += [f"• {n}\n  {d}\n  {u}" for n, u, d in cairam]
        avisar("Sites em baixo", "\n".join(linhas))
    if voltaram:
        linhas = ["✅ Voltaram ao ar:", ""]
        linhas += [f"• {n}" for n, _ in voltaram]
        avisar("Sites voltaram ao ar", "\n".join(linhas))

    ESTADO.write_text(json.dumps({
        "verificado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "em_baixo": sorted(v["nome"] for v in agora.values() if not v["vivo"]),
        "sites": agora,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    em_baixo = [v["nome"] for v in agora.values() if not v["vivo"]]
    print(f"\n{len(sites)} sites, {len(em_baixo)} em baixo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
