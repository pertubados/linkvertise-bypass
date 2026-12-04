<div align="center">

# Linkvertise Bypass

**Cola o link do Linkvertise. Recebe o link de destino.**

CLI em Python que automatiza o fluxo de acesso do Linkvertise e devolve a URL final. Open source, feita para a **Competição dos Devs da CodeNexus**.

[Comunidade CodeNexus](https://discord.gg/codenexus) · [Repositório](https://github.com/SEU-USUARIO/linkvertise-bypass)

</div>

## O que dá para fazer

| Recurso | Como funciona |
| --- | --- |
| **Resolver um link** | Você passa a URL do Linkvertise e a CLI devolve o destino final no campo `destination`. |
| **Pular a interação com anúncios** | As tarefas de ad são concluídas com o `completion_token` emitido pelo próprio servidor. Nenhuma janela de anúncio precisa ser aberta. |
| **Acompanhar o timer do servidor** | Links novos têm espera de 30 a 60 minutos controlada pelo servidor. Com `--wait`, a CLI acompanha e prossegue sozinha quando o timer vence. |
| **Resolver vários links de uma vez** | Coloque uma URL por linha em `links.txt` e use `-f` com `--out` para salvar os destinos. |
| **Funcionar sem navegador** | A engine principal usa apenas HTTP e GraphQL. O Chromium/Brave entra só como fallback. |

<details>
<summary>Ver uma saída real</summary>

```json
{
  "source": "https://linkvertise.com/access/1239053/LEcCHJzKXXJK",
  "destination": "https://skrat.im/xrcxch",
  "method": "graphql-target",
  "notes": [
    "target host: skrat.im",
    "title: NEW 4 Roblox Scripts [NO KEY]",
    "ad 6b1346aee02eb: DONE"
  ]
}
```

</details>

## Rode na sua máquina

Você precisa de **Python 3.10+** e `pip`. O navegador só é necessário se quiser usar a engine de fallback.

```bash
git clone https://github.com/SEU-USUARIO/linkvertise-bypass.git
cd linkvertise-bypass
pip install -r requirements.txt
```

Para instalar o Chromium usado pelo fallback:

```bash
python -m playwright install chromium
```

No Windows, se preferir usar o Brave já instalado, não precisa baixar nada: passe `--brave`.

Rode um link:

```bash
python lv_bypass.py "https://linkvertise.com/access/1239053/LEcCHJzKXXJK" --no-browser --json
```

O texto depois de `"destination"` é o link final. Se ele vier `null`, confira `notes`: `server wait remaining: XXXs` significa que o timer ainda não venceu. Rode de novo depois, ou use `--wait`.

### Opções

| Opção | O que faz |
| --- | --- |
| `--no-browser` | usa só HTTP + GraphQL |
| `--wait` | espera o timer do servidor e continua automaticamente |
| `--max-wait SEG` | limite de espera, padrão `7200` |
| `--brave` | usa o Brave instalado no lugar do Chromium |
| `--brave-path CAMINHO` | caminho explícito para o `brave.exe` |
| `--headed` | abre a janela do navegador |
| `--no-turbo` | não acelera timers da interface |
| `--timeout SEG` | timeout do navegador, padrão `45` |
| `--json` | uma linha JSON por link |
| `-o, --out ARQUIVO` | salva apenas os destinos no arquivo |

Para resolver vários links, edite `links.example.txt`, salve como `links.txt` e rode:

```bash
python lv_bypass.py -f links.txt --no-browser --json --out resultados.txt
```

## Por dentro do projeto

A CLI tem três engines e tenta uma depois da outra:

- **HTTP** — segue redirects e procura o destino no HTML, filtrando scripts, fontes, CDNs e links de privacidade.
- **GraphQL** — consulta `getContent` em `publisher.linkvertise.com/graphql`, conclui `WaitTask` e `AdTask` e lê o campo `DetailPageTargetData { url, paste }`. É a engine principal e não depende de seletores de tela.
- **Browser** — com Playwright, intercepta respostas de rede, captura popups e `window.open`, e clica nas etapas em vários idiomas.

| Caminho | O que você encontra |
| --- | --- |
| [`lv_bypass.py`](lv_bypass.py) | CLI completa, com as três engines |
| [`requirements.txt`](requirements.txt) | dependências Python |
| [`links.example.txt`](links.example.txt) | modelo para resolução em lote |

O tempo de espera inicial pertence ao servidor do Linkvertise e não é encurtado por código cliente. Links premium-only exigem conta e não são contornados. Se o Linkvertise renomear as operações GraphQL, os nomes em `GET_CONTENT` e `COMPLETE_TASK` precisam ser atualizados.

## Licença

[MIT](LICENSE).
