# Envio diário Winthor → WebJasper

## Para que serve

Todo dia, às 05:00 (horário de Rio Branco), este serviço lê no Winthor os
fornecedores, os produtos e as vendas do dia anterior (D-1) das lojas
configuradas e envia tudo para a API da WebJasper. Roda sozinho, dentro de um
contêiner Docker.

**O banco é acessado somente para leitura.** Todas as consultas são `SELECT`;
nada é gravado no Winthor.

## Como subir

1. Copie `.env.example` para `.env` e preencha (variáveis abaixo).
2. `docker compose up -d --build`
3. Confira: `docker compose logs -f envio` e `http://127.0.0.1:8081/health` (acessível só no próprio servidor).

Ao iniciar, o serviço já faz um envio dos dias pendentes; depois dorme até o
próximo horário. O `.env` guarda senhas: nunca o envie por e-mail nem o
coloque em repositório.

## Variáveis do `.env`

| Variável | Para que serve |
|---|---|
| `ORACLE_USER`, `ORACLE_PASSWORD` | Usuário (somente leitura) e senha do Winthor |
| `ORACLE_DSN` | Endereço do banco, ex.: `servidor:1521/servico` |
| `WEBJASPER_CNPJ` | CNPJ da empresa na WebJasper (usado na autenticação) |
| `WEBJASPER_USUARIO`, `WEBJASPER_SENHA` | Credenciais da API da WebJasper |
| `LOJAS` | Códigos das filiais a enviar, separados por vírgula (`1,2,5,6,8`) |
| `HORARIO_ENVIO` | Hora do envio diário, `HH:MM` (`05:00`) |
| `SIMULAR` | `true` (padrão): não envia dados, só grava arquivos (ainda autentica e lê `/lojas` na WebJasper). `false`: envia de verdade |
| `ORACLE_CLIENT_DIR` | Opcional. Já definido na imagem; não mexa. Deixá-lo vazio (`ORACLE_CLIENT_DIR=`) no `.env` quebra a conexão com o Oracle: não o defina |
| `DIR_SAIDA`, `DIR_DADOS` | Opcionais. Padrão `saida` e `dados` (já montados como pastas do servidor) |

Depois de mudar o `.env`: `docker compose up -d` (recria o contêiner).
Com um `.env` errado o contêiner fica reiniciando; veja `docker compose logs envio`.

## Comandos manuais

Executados dentro do contêiner em funcionamento:

```
docker compose exec envio python -m app.cli --data 2026-12-01
docker compose exec envio python -m app.cli --data 2026-12-01 --simular
docker compose exec envio python -m app.cli --so vendas
```

- `--data AAAA-MM-DD` reenvia um dia já encerrado (hoje ou futuro é recusado).
  Reenviar é seguro: a WebJasper atualiza os registros em vez de duplicar.
  O `--data` nunca altera o controle automático (`dados/estado.json`), então é
  sempre seguro; ao recuperar vários dias, use do mais antigo ao mais novo só
  por legibilidade, não por correção.
- `--simular` gera os arquivos JSON em `saida/AAAA-MM-DD/` sem enviar dados (autentica e lê `/lojas` normalmente).
- `--so fornecedores|produtos|vendas` limita a um tipo.
- Sem `--data`, envia os dias pendentes (como o ciclo automático).
- **Atenção:** com `SIMULAR=false`, qualquer comando sem `--simular` envia de verdade.

## Como ler o log

`docker compose logs --tail 200 envio` (ou `-f` para acompanhar). Para cada
tipo e loja aparece uma linha com registros lidos, descartados (produto sem
EAN; em fornecedores, também os sem CNPJ/CPF), lotes enviados e totais inseridos/atualizados devolvidos pela WebJasper.
Linhas `ERROR` indicam algo que não foi enviado; `WARNING` indica, por
exemplo, loja de `LOJAS` que não existe na WebJasper (as demais seguem).

O comando `docker compose ps` mostra `healthy` ou `unhealthy`. O endereço
`/health` devolve 503 se o último ciclo teve falha; após um ciclo com falha
o serviço tenta de novo a cada hora. Um dia sem movimento
(feriado, loja fechada) não é erro.

## Dias perdidos

O serviço guarda em `dados/estado.json` o último dia enviado com sucesso de
cada tipo. A cada ciclo (e ao iniciar) ele envia os dias que faltam, do mais
antigo ao mais novo, **até 7 dias para trás**. Servidor desligado às 05:00
se recupera sozinho. Dias com mais de 7 dias não são recuperados automaticamente: o log mostra
uma linha `ERROR` listando esses dias e o comando para reenviá-los
(`python -m app.cli --data AAAA-MM-DD`).
Envios simulados não contam como dia enviado.

## Passar da simulação para o envio real

O padrão é `SIMULAR=true`: nenhum dado é enviado, apenas gravado em `saida/` (o serviço ainda autentica na WebJasper e lê `/lojas`).

1. Deixe rodar simulado e confira os arquivos em `saida/`.
2. **O envio real é uma decisão deliberada, a ser tomada pelo responsável
   (Carlos) depois de conferir os arquivos. Não mude sem esse aval.**
3. Só então edite o `.env` para `SIMULAR=false` e rode `docker compose up -d`.
