# Robô Encerramento GCPJ

Projeto web para receber planilhas `.xlsx`, consultar cada GCPJ no sistema do Bradesco e preencher a coluna **DATA DO ENCERRAMENTO** com a data encontrada no detalhe do processo.

## O que esta versão entrega

- interface web mais polida para upload, acompanhamento e download;
- fila local de jobs com processamento um por vez;
- botão de **cancelar job** para execuções em fila ou em andamento;
- persistência local de status em SQLite;
- processamento da planilha com `openpyxl`;
- localização automática do cabeçalho **DATA DO ENCERRAMENTO** na primeira linha, mesmo se ele mudar de coluna;
- automação do GCPJ com Playwright usando conexão ao Chrome já aberto com depuração remota.

## Observação importante

O fluxo continua preparado para o modo visual atual:

1. abrir o Chrome manualmente com porta de depuração;
2. acessar a extensão Whom manualmente;
3. entrar no GCPJ manualmente;
4. deixar a aba do GCPJ aberta;
5. só depois iniciar o site e os jobs.

A etapa headless fica para a próxima fase.

## Estrutura

```text
app/
  api/main.py           # FastAPI e rotas web
  core/gcpj.py          # automação Playwright do GCPJ
  core/planilha.py      # leitura/escrita da planilha e regra dos cabeçalhos
  core/db.py            # persistência SQLite dos jobs
  core/models.py        # modelos e estados dos jobs
  worker/runner.py      # fila local e processamento sequencial
  templates/            # páginas HTML
```

## Instalação

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

## Como abrir o Chrome para o robô assumir a sessão

```bash
"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\chrome_gcpj_debug"
```

Depois disso:

1. abra a extensão Whom;
2. entre no GCPJ;
3. deixe a aba principal do GCPJ aberta.

## Como rodar o site

```bash
uvicorn app.api.main:app --reload
```

Depois acesse:

```text
http://127.0.0.1:8000
```

## Regras da planilha

- o robô procura o cabeçalho **DATA DO ENCERRAMENTO** na primeira linha;
- se esse cabeçalho estiver em outra coluna, ele usa essa coluna automaticamente;
- o cabeçalho **GCPJ** também é procurado automaticamente quando existir;
- linhas já preenchidas podem ser puladas quando `SKIP_FILLED_ROWS=true`.

## Variáveis de ambiente úteis

- `REMOTE_DEBUGGING_URL` (padrão: `http://127.0.0.1:9222`)
- `BROWSER_MODE` (padrão: `cdp`)
- `HEADLESS` (padrão: `false`)
- `DEFAULT_SHEET` (opcional)
- `COLUMN_GCPJ` (fallback, padrão: `A`)
- `COLUMN_DATA_ENCERRAMENTO` (fallback, padrão: `G`)
- `SKIP_FILLED_ROWS` (padrão: `true`)

## Fluxo de uso

1. abrir o Chrome com depuração remota;
2. acessar o GCPJ via Whom;
3. subir a planilha no site;
4. acompanhar o job na página de detalhe;
5. cancelar o job se necessário;
6. baixar a planilha processada.
