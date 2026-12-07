# Vigia dos sites

Bate à porta dos 22 sites do Rodrigo de 5 em 5 minutos e avisa no Telegram quando um deixa de responder.

## Porque existe

A 07/12/2026 o disco da VPS encheu, os sites foram abaixo e **nenhum alerta saiu**. A vigia que já existia (`hub/health-alert.py`, na VPS) olha para seis serviços internos do hub e para nenhum site, e corre dentro da própria máquina que vigia: VPS morta, alerta morto com ela.

Esta vigia vive no GitHub, fora da VPS, e olha pela porta da rua.

## Como decide

- **Em baixo:** não responde (timeout, ligação recusada, DNS) ou devolve um erro 5xx.
- **Vivo:** qualquer outra resposta (200, 302, 403, 404). Um 404 quer dizer que o servidor está de pé e respondeu.

Duas tentativas antes de declarar em baixo, para não disparar com um soluço de rede. Avisa **por mudança de estado**, nunca a cada corrida.

## Se o Telegram falhar

A API do Telegram recusa de vez em quando uma ligação vinda dos servidores do GitHub. O envio tenta três vezes e, se falhar as três, **abre uma issue neste repositório**, que o GitHub notifica por email e pela app. Um aviso chato vale mais que um aviso perdido.

## Acrescentar ou tirar um site

Editar o segredo `SITES` em Settings → Secrets → Actions: um JSON com uma entrada por site, `nome` (o que aparece no Telegram) e `url`. O `sites.json` deste repositório é só um exemplo, usado quando o segredo não está posto.

## Correr à mão

```bash
python3 vigia.py --teste      # mostra o resultado, não envia nada
```

No GitHub: separador **Actions** → **Vigia dos sites** → **Run workflow**.

## Segredos

`TELEGRAM_TOKEN`, `TELEGRAM_CHAT` e `SITES` vivem em Settings → Secrets → Actions. O `SITES` guarda os serviços internos (os endereços internos), para este repositório poder ser público sem dizer ao mundo que endereços existem na VPS. Não estão no código. Os workflows abertos a partir de forks não têm acesso a eles.

## Estado

`estado.json` é escrito a cada corrida e só vai a commit quando algo muda, o que de caminho dá o histórico dos incidentes no `git log`.

**Este repositório é público**, e de propósito: os Actions não têm limite de minutos em repositórios públicos, e é isso que permite correr de 5 em 5 minutos sem pagar nada. Por isso **a lista de sites não vive aqui**: vem toda do segredo `SITES`, e no `estado.json` cada site fica como uma chave opaca com o rótulo `serviço interno`. Os nomes reais existem só em memória, para o alerta do Telegram, e as mensagens de commit do estado dizem só a contagem. Quem abrir este repositório vê o motor e mais nada: nem endereços, nem a carteira de clientes de ninguém.
