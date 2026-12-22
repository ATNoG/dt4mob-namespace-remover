[To read this README in English, CLICK HERE](README.md)

# Namespace Remover

O **Namespace Remover** é um utilitário de linha de comandos da plataforma
**DT4MOB** que elimina em massa Things de uma instância
[Eclipse Ditto](https://www.eclipse.org/ditto/). Autentica-se no fornecedor de
identidade com a concessão OIDC `password`, pesquisa as Things que correspondam
a um conjunto de namespaces e/ou a um filtro
[RQL](https://www.eclipse.org/ditto/basic-rql.html) (seguindo o cursor de
pesquisa até não restarem resultados), mostra um resumo e pede confirmação, e
só depois as elimina uma a uma.

A pasta do projeto e o pacote Python chamam-se `namespace_eraser` /
`namespace-eraser`, e o analisador da linha de comandos identifica-se como
**Bulk Things Eraser** (é este o nome mostrado por `--help`). Todos estes nomes
referem-se à mesma ferramenta, que nos entregáveis do DT4MOB se chama Namespace
Remover.

> **Aviso: destrutivo e irreversível.** Antes de eliminar, a ferramenta lista
> tudo o que corresponde e pede confirmação, mas **com `-y`/`--yes` não há
> qualquer confirmação** e as eliminações são enviadas para o Ditto logo a
> seguir à pesquisa. Não existe modo dry-run nem forma de anular.
> **`--namespaces` sem `--query` elimina TODAS as Things desses namespaces, e
> `--query` sem `--namespaces` atua sobre todos os namespaces que o utilizador
> OIDC configurado pode ver.** É obrigatório pelo menos um dos dois argumentos:
> sem nenhum, a ferramenta não elimina nada e termina com um erro de utilização.
> O resumo mostra o número de Things e os filtros, o que ajuda a detetar um
> filtro vazio ou demasiado abrangente, mas execute sempre primeiro o mesmo
> filtro na API de pesquisa do Ditto para verificar o que ele devolve, e faça
> uma cópia de segurança se os dados forem importantes.

## O que faz e quando utilizar

A plataforma DT4MOB mantém normalmente o Ditto limpo através do
[garbage-collector](https://github.com/ATNoG/dt4mob-platform/tree/main/services/dt4mob-garbage-collector),
que elimina periodicamente as Things cujo `attributes/expiry_ts` está no
passado. As Things que nunca tiveram o atributo `expiry_ts` nunca são
selecionadas por ele. É o caso de entidades estáticas, como sinais de trânsito e
barreiras de segurança, ou de dados desatualizados criados antes de o atributo
ter sido introduzido.

O Namespace Remover cobre essa lacuna:

| | Garbage Collector | Namespace Remover |
| :--- | :--- | :--- |
| Acionamento | Periódico (CronJob do Kubernetes) | Execução única: periódica (cron do sistema ou CronJob do Kubernetes, com `-y`) ou lançada manualmente |
| Critério de seleção | `expiry_ts` no passado | Namespaces e/ou qualquer filtro RQL indicado na linha de comandos |
| Things sem `expiry_ts` | Nunca eliminadas | Podem ser eliminadas |
| Mecanismo de eliminação | Comandos de eliminação do Ditto Protocol sobre WebSocket | `DELETE` HTTP na API REST do Ditto |

Utilizações típicas: limpar um namespace inteiro após um teste ou uma migração,
ou remover um grupo de entidades estáticas obsoletas selecionadas por atributo.

## Como funciona

1. **Autenticar** - realiza uma concessão OIDC `password` contra
   `<base_url>/auth/realms/<realm>/protocol/openid-connect/token` (caminho do
   Keycloak) e obtém um token de acesso e um token de atualização. Se falhar, a
   execução termina com estado de saída 1. Uma resposta sem `refresh_token`
   também conta como falha (é registada como resposta inesperada).
2. **Atualizar** - antes de cada página de pesquisa, incluindo a primeira, a
   ferramenta compara a hora atual com a expiração do token de acesso e, se
   faltarem menos de 30 segundos (`Auth.MARGIN` em `oidc.py`), obtém um novo
   token de acesso com o token de atualização. Se a resposta da atualização não
   trouxer um novo token de atualização, mantém-se o anterior. Se a renovação
   falhar, a execução termina com estado de saída 1 (nesta altura ainda nada foi
   eliminado).
3. **Pesquisar** - envia `POST <base_url>/api/2/search/things` com um corpo
   codificado como formulário: `fields=thingId`, mais `namespaces=<a,b,...>` e
   `filter=<RQL>` quando indicados, e `option=cursor(<cursor>)` para as páginas
   seguintes à primeira. O tamanho da página não é definido pela ferramenta,
   pelo que se aplica o valor predefinido do Ditto. Se a pesquisa falhar (erro
   HTTP, de ligação ou de tempo limite), o erro é registado e a execução termina
   com estado de saída 1.
4. **Paginar** - se a resposta incluir um `cursor`, é pedida a página seguinte e
   os passos 2-3 repetem-se. O ciclo termina quando não há cursor ou quando uma
   página não tem Things. A pesquisa completa termina antes de ser eliminado
   seja o que for, e os identificadores encontrados ficam guardados em memória.
   Se não for encontrada nenhuma Thing, a execução termina com estado de saída 0
   sem perguntar nada.
5. **Confirmar** - a menos que seja indicado `-y`/`--yes`, a ferramenta imprime
   um resumo (número de Things, namespaces, query e até 10 identificadores de
   exemplo seguidos de `... and N more`) e pergunta
   `This cannot be undone. Delete these things? [y/N]: `. Só `y` ou `yes` (em
   qualquer combinação de maiúsculas e minúsculas) continua; qualquer outra
   resposta, uma resposta vazia (Enter) ou o fim da entrada aborta com
   `Aborted, nothing was deleted` e estado de saída 1.
   Ctrl+C no pedido interrompe-o de imediato (sem esperar por Enter) e conta
   como recusa: é impressa uma linha em branco e a execução aborta como acima
   (estado de saída 1, nada eliminado, logout OIDC feito). Se a entrada não for
   um terminal interativo (por exemplo, quando executada a partir do cron) e
   `-y`/`--yes` não tiver sido indicado, o resumo é impresso, um erro pede
   `-y`/`--yes` e a execução termina com estado de saída 1 sem eliminar nada.
   Com `-y`/`--yes`, não é impresso nenhum resumo: a ferramenta apenas regista
   `N thing(s) found, deleting (-y/--yes given)` e prossegue.
6. **Eliminar** - para cada `thingId` devolvido, envia
   `DELETE <base_url>/api/2/things/<thingId>`, de forma sequencial, em grupos de
   50 (`BATCH_SIZE` em `delete.py`). Antes de cada grupo, o token de acesso
   é verificado e renovado como no passo 2, porque a confirmação pode ter
   demorado algum tempo; se a renovação falhar, a execução termina com estado de
   saída 1 e as Things restantes não são eliminadas. O `thingId` é codificado
   para URL (o `:` entre o namespace e o nome é preservado). Um `DELETE`
   falhado é registado e a ferramenta passa à Thing seguinte.
7. **Terminar** - seja qual for o resultado depois de autenticada (sucesso, erro,
   aborto ou interrupção com Ctrl+C), a sessão HTTP é fechada e a sessão OIDC é terminada (com o
   melhor esforço) com um
   `POST <base_url>/auth/realms/<realm>/protocol/openid-connect/logout`
   (`client_id` e `refresh_token`), o que invalida o token de atualização. Uma
   falha neste passo produz apenas um aviso. Se algum `DELETE` tiver falhado, o
   estado de saída é 1. Se a execução for interrompida com Ctrl+C durante a
   pesquisa ou a eliminação (fora do pedido de confirmação), a tarefa em curso é
   cancelada, é registado `ERROR: Interrupted by the user` e o estado de saída é
   130, sem traceback; as Things já eliminadas continuam eliminadas.

O programa faz uma única execução e termina. Cada pedido ao Ditto leva o token
de acesso como `Authorization: Bearer <token>`, pelo que o Ditto aplica as
permissões do utilizador OIDC configurado.

## Pré-requisitos

| Requisito | Detalhes |
| :--- | :--- |
| Python | 3.13 ou superior (`requires-python = ">=3.13"`, `.python-version` = `3.13`) |
| [uv](https://docs.astral.sh/uv/) | Gestão de dependências (ou qualquer ferramenta compatível com PEP 517/518) |
| Eclipse Ditto | Instância com o serviço Things-Search ativado e acessível por HTTPS (HTTP simples apenas para testes locais) em `<base_url>/api/2/` |
| Fornecedor OIDC | Endpoint do tipo Keycloak em `<base_url>/auth/realms/<realm>/protocol/openid-connect/token`, com um utilizador e um cliente que permitam a concessão `password` (o cliente é usado sem segredo) |
| Acesso à rede | Da máquina que executa a ferramenta até `base_url` |

Dependências Python (declaradas em `pyproject.toml`): `aiohttp`,
`pydantic-settings` (que traz o `pydantic`) e `argparse`. O código usa o módulo
`argparse` da biblioteca padrão, pelo que o pacote `argparse` aí indicado é
redundante. O grupo de desenvolvimento acrescenta `ruff` e `ty`.

## Instalação

```bash
cd namespace_eraser
uv sync
```

O `uv sync` cria o `.venv` e instala as dependências a partir de `uv.lock`
(incluindo o grupo de desenvolvimento).

Em alternativa, o repositório disponibiliza um ambiente
[devenv](https://devenv.sh/) (`devenv.nix`, `devenv.yaml`) que ativa o Python e
executa `uv sync` automaticamente (`devenv shell`).

Depois, crie o ficheiro de configuração a partir do exemplo:

```bash
cp config.toml.example config.toml
```

O `config.toml` contém credenciais e é ignorado pelo git. Não o inclua em
nenhum commit.

## Configuração

As definições são lidas com
[pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
a partir de duas fontes, por esta ordem de prioridade:

1. **Variáveis de ambiente** (prioridade mais alta).
2. **`config.toml`**.

Aplicam-se os valores predefinidos quando uma chave não está definida em
nenhuma das duas. Os ficheiros `.env` não são lidos. A forma recomendada de
configurar a ferramenta é o `config.toml`; as variáveis de ambiente podem ser
usadas em vez dele ou para substituir os seus valores.

O ficheiro é o `config.toml` da pasta do projeto, junto a `main.py`
(`CONFIG_FILE` em `settings.py`), independentemente do diretório a partir do
qual a ferramenta é lançada. Se o ficheiro não existir não é gerado nenhum erro
por si só: as definições ficam com os valores predefinidos (cadeias vazias),
salvo se forem fornecidas através de variáveis de ambiente.

No arranque, a ferramenta verifica (`Settings.check()`) se `base_url`,
`oidc.realm`, `oidc.username`, `oidc.password` e `oidc.client_id` estão
definidos (`oidc.scope` tem valor predefinido). Se algum faltar, termina com estado 1 e
uma mensagem da forma `Missing configuration: base_url, oidc.realm, ... Set them
in config.toml (next to main.py) or via environment variables.`

| Chave TOML | Variável de ambiente | Predefinição | Descrição |
| :--- | :--- | :--- | :--- |
| `base_url` | `BASE_URL` | `""` (obrigatória) | URL base da instância Ditto, com esquema e sem barra final (ex.: `https://ditto.example.com`). Usado tanto para o endpoint de token OIDC como para a API do Ditto (`<base_url>/api/2/`). |
| `[oidc]` `realm` | `OIDC__REALM` | `""` (obrigatória) | Realm do Keycloak do utilizador. |
| `[oidc]` `username` | `OIDC__USERNAME` | `""` (obrigatória) | Nome de utilizador OIDC. |
| `[oidc]` `password` | `OIDC__PASSWORD` | `""` (obrigatória) | Palavra-passe OIDC. |
| `[oidc]` `client_id` | `OIDC__CLIENT_ID` | `""` (obrigatória) | ID do cliente OIDC. |
| `[oidc]` `scope` | `OIDC__SCOPE` | `"openid"` | Âmbito OIDC a solicitar. |

As chaves aninhadas usam `__` como delimitador e não há prefixo. Os nomes não
distinguem maiúsculas de minúsculas (comportamento predefinido do
pydantic-settings). Só são lidas `BASE_URL` e as variáveis `OIDC__*`: nomes
simples como `USERNAME` ou `PASSWORD` são ignorados.

Exemplo de `config.toml` (mesmas chaves e valores de exemplo que o `config.toml.example`):

```toml
base_url = "https://<base_api_url>"

[oidc]
realm = "realm"
username = "username"
password = "password"
client_id = "client_id"
scope = "openid" # default if omitted
```

Exemplo usando apenas variáveis de ambiente:

```bash
BASE_URL="https://ditto.example.com" \
OIDC__REALM="my-realm" \
OIDC__USERNAME="<user>" \
OIDC__PASSWORD="<password>" \
OIDC__CLIENT_ID="ditto" \
uv run main.py --namespaces example
```

## Utilização

Execute a partir do diretório do repositório:

```bash
uv run main.py [--namespaces NS [NS ...]] [--query RQL] [-y]
```

(`python main.py ...` também funciona dentro do ambiente virtual.)

| Argumento | Tipo | Descrição |
| :--- | :--- | :--- |
| `--namespaces` | Zero ou mais cadeias de caracteres | Restringe a pesquisa a estes namespaces (enviados como lista separada por vírgulas). Sem `--query`, são eliminadas **todas** as Things dos namespaces indicados. |
| `--query` | Cadeia de caracteres | [Filtro RQL](https://www.eclipse.org/ditto/basic-rql.html) do Ditto. Apenas as Things correspondentes são eliminadas. Combinado com `--namespaces`, aplicam-se ambos os critérios. |
| `-y`, `--yes` | Opção (flag) | Ignora a confirmação interativa e elimina de imediato as Things correspondentes. Obrigatório quando o programa não é executado a partir de um terminal interativo (por exemplo, a partir do cron). **Não é mostrado nenhum resumo nem pedida nenhuma confirmação.** |

Tem de ser indicado pelo menos um de `--namespaces` e `--query`, com um valor
não vazio. Sem `-y`/`--yes`, a ferramenta mostra o que encontrou e pede
confirmação antes de eliminar (ver [Como funciona](#como-funciona)).
Comportamento consoante a combinação, depois de a eliminação ser confirmada (ou
de ser indicado `-y`/`--yes`):

| Invocação | Efeito |
| :--- | :--- |
| `--namespaces A B` | Elimina **todas** as Things dos namespaces `A` e `B`. |
| `--query '<RQL>'` | Elimina todas as Things que correspondam ao filtro, em **qualquer** namespace que o utilizador possa ver. |
| `--namespaces A --query '<RQL>'` | Elimina as Things do namespace `A` que correspondam ao filtro. |
| *(sem argumentos)* | Não elimina nada: erro de utilização, estado de saída 2. |
| `--namespaces` sem valores, ou `--query ""` | Um valor vazio ou em branco conta como não indicado. Se nenhum dos argumentos tiver valor, equivale a não ter argumentos (erro de utilização, estado de saída 2). Se o outro tiver valor, aplica-se apenas esse critério (por exemplo, `--namespaces A --query ""` elimina todas as Things de `A`). |

Sem nenhum filtro, a ferramenta termina antes de contactar o fornecedor de
identidade ou o Ditto, e o argparse imprime a utilização e uma mensagem de erro
como:

```
usage: Bulk Things Eraser [-h] [--namespaces [NAMESPACES ...]] [--query QUERY]
                          [-y]
Bulk Things Eraser: error: at least one of --namespaces or --query must be provided
```

Exemplos:

```bash
# All Things in one namespace (asks for confirmation)
uv run main.py --namespaces example

# All Things in several namespaces
uv run main.py --namespaces example org.other

# Things of one namespace selected by attribute
uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")'

# Things in any namespace whose id contains "test" (use with caution)
uv run main.py --query 'like(thingId,"*test*")'

# Same as the third example, but without asking for confirmation
# (for scripts and cron; there is no summary and no chance to abort)
uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")' -y
```

Exemplo do passo de confirmação (as Things só são eliminadas depois de
responder `y` ou `yes`):

```
$ uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")'
3 thing(s) found and about to be PERMANENTLY deleted.
  namespaces: example
  query:      eq(attributes/type,"road_sign")
    - example:sign-001
    - example:sign-002
    - example:sign-003
This cannot be undone. Delete these things? [y/N]: y
Deleting thing example:sign-001
Deleting thing example:sign-002
Deleting thing example:sign-003
```

São listados no máximo 10 identificadores, seguidos de `... and N more` quando
há outros. Apenas com `--query`, a linha `namespaces` mostra `(all)`; apenas com
`--namespaces`, a linha `query` mostra `(none)`.

Coloque a expressão RQL entre aspas para que a shell não interprete os
parênteses nem as aspas. A sintaxe dos filtros está descrita na
[documentação RQL do Ditto](https://www.eclipse.org/ditto/basic-rql.html).

### Saída

O registo de logs é configurado no arranque (`logging.basicConfig(level=INFO)`,
formato `LEVEL: message`), pelo que as mensagens `INFO`, `WARNING` e `ERROR` são
escritas no erro padrão. Além disso, o resumo de confirmação e o pedido (ver
[Utilização](#utilização)) e, para cada Thing, `Deleting thing <thingId>` são
impressos na saída padrão com `print`. Esta última é impressa (e enviada de
imediato, pelo que aparece logo mesmo quando a saída é redirecionada) mesmo
antes de enviar o `DELETE`, pelo que a linha aparece também para as Things cuja
eliminação falha a seguir.

Execução bem-sucedida (saída padrão):

```
Deleting thing example:sign-001
Deleting thing example:sign-002
```

Nada correspondeu (erro padrão; não é feita nenhuma pergunta e o estado de
saída é 0):

```
INFO: No things found, stopping
```

Confirmação recusada, ou resposta vazia, fim da entrada ou Ctrl+C no pedido
(erro padrão; estado de saída 1, nada foi eliminado):

```
INFO: Aborted, nothing was deleted
```

Não é um terminal interativo e `-y`/`--yes` não foi indicado (erro padrão,
depois do resumo; estado de saída 1, nada foi eliminado):

```
ERROR: Confirmation is required but the input is not interactive. Use -y/--yes to delete without asking
INFO: Aborted, nothing was deleted
```

Com `-y`/`--yes` (erro padrão):

```
INFO: 3 thing(s) found, deleting (-y/--yes given)
```

Token prestes a expirar (erro padrão):

```
WARNING: The token is about to expire. Renewing the token
```

Um `DELETE` falha (erro padrão; a execução continua e termina com estado de
saída 1):

```
ERROR: failed to delete thing example:sign-002 with error: 403, message='Forbidden', url='https://ditto.example.com/api/2/things/example:sign-002'
ERROR: 1 thing(s) could not be deleted
```

Falha da pesquisa ou da autenticação (erro padrão; estado de saída 1):

```
ERROR: failed to search things with error: 400, message='Bad Request', url='https://ditto.example.com/api/2/search/things'
ERROR: The search failed
ERROR: Stopping, nothing was deleted
```

```
ERROR: failed to acquire tokens with error: 401, message='Unauthorized', url='https://ditto.example.com/auth/realms/my-realm/protocol/openid-connect/token'
ERROR: Could not authenticate, stopping
```

Se o token não puder ser renovado entre dois grupos de eliminações, a execução
termina com `ERROR: Could not renew the token` e
`ERROR: Stopping, the remaining things were not deleted` (estado de saída 1; as
Things já eliminadas continuam eliminadas).

Se o fim da sessão OIDC falhar, é impresso um aviso
(`WARNING: failed to end the OIDC session: <error>`) e o estado de saída não é
afetado.

### Estado de saída

| Estado | Significado |
| :--- | :--- |
| `0` | A execução terminou e nenhum `DELETE` falhou (inclui "No things found"). |
| `1` | Configuração em falta; a autenticação falhou; a renovação do token falhou (antes de uma página de pesquisa, caso em que nada foi eliminado, ou antes de um grupo de eliminações, caso em que as Things já eliminadas continuam eliminadas e as restantes não são eliminadas); a pesquisa falhou (nada foi eliminado); a eliminação não foi confirmada (resposta diferente de `y`/`yes`, resposta vazia ou fim da entrada: `Aborted, nothing was deleted`); a entrada não é um terminal interativo e `-y`/`--yes` não foi indicado (nada foi eliminado); ou pelo menos um `DELETE` falhou (comunicado no fim, depois de todas as Things serem processadas). Ctrl+C no pedido de confirmação também dá 1 (`Aborted, nothing was deleted`). |
| `2` | Erro de utilização: não foi indicado nem `--namespaces` nem `--query` (ou ambos estão vazios), ou um argumento é inválido. Não é eliminado nada. |
| `130` | Interrompido com Ctrl+C durante a pesquisa ou a eliminação (`ERROR: Interrupted by the user`). As Things já eliminadas continuam eliminadas; a sessão HTTP é fechada e a sessão OIDC é terminada. |

## Permissões necessárias

O utilizador OIDC é a identidade com que o Ditto avalia cada pedido, pelo que
tem de poder ler as Things que deve encontrar (a pesquisa só devolve as Things a
que o utilizador tem acesso) e eliminá-las (as políticas do Ditto têm de
conceder ao utilizador acesso de escrita a cada Thing, e o utilizador tem de
estar autorizado a usar as APIs Things-Search e Things). As Things que o
utilizador não consegue ver não são devolvidas pela pesquisa e, por isso, nunca
são eliminadas; uma Thing que o utilizador consegue ver mas não eliminar produz
um erro registado (ver [Limitações conhecidas](#limitações-conhecidas-e-comportamento-em-caso-de-erro)).

## Limitações conhecidas e comportamento em caso de erro

Estas são propriedades factuais da implementação atual:

- **Confirmação, mas sem dry-run.** A menos que seja indicado `-y`/`--yes`, a
  ferramenta mostra quantas Things correspondem, os filtros e até 10
  identificadores, e só elimina depois de um `y`/`yes` explícito. Não é um modo
  dry-run: não existe nenhuma opção para listar as correspondências sem o
  pedido de confirmação, e a lista mostrada é parcial quando há mais de 10
  Things.
- **Com `-y`/`--yes` não há qualquer confirmação.** As Things encontradas são
  eliminadas de imediato, sem resumo. Sem terminal (por exemplo, a partir do
  cron), `-y`/`--yes` é obrigatório; caso contrário, não é eliminado nada.
- **Um filtro é obrigatório, mas pode ainda assim ser abrangente.**
  `--namespaces` sozinho elimina todas as Things desses namespaces, e `--query`
  sozinho atua sobre todos os namespaces que o utilizador pode ver (ver
  [Utilização](#utilização)). O resumo mostra a contagem e os filtros para
  tornar mais fácil reparar num filtro vazio ou demasiado abrangente, mas só é
  mostrado sem `-y`/`--yes`.
- **A eliminação é irreversível.** Não há forma de anular; verifique primeiro o
  filtro e mantenha uma cópia de segurança se os dados forem importantes.
- **A lista é um instantâneo.** Todas as Things são pesquisadas primeiro e
  guardadas em memória, e eliminadas depois, possivelmente após uma longa espera
  pela confirmação. As Things criadas entretanto não são eliminadas, e as que
  entretanto desapareceram são comunicadas como `DELETE` falhados.
- **Os erros de pesquisa interrompem a execução.** Um erro HTTP, de ligação ou de
  tempo limite na pesquisa (por exemplo, um filtro RQL inválido, um token
  rejeitado ou um erro do servidor) é registado e a execução termina com estado
  de saída 1. Como a pesquisa termina antes da primeira eliminação, nesse ponto
  ainda nada foi eliminado.
- **Os erros de eliminação são registados e ignorados.** Se um `DELETE` falhar
  (por exemplo, 403, 404, 401 ou um tempo limite), o erro é registado com o
  `thingId` e a ferramenta passa à Thing seguinte. Não há nova tentativa. No fim,
  a ferramenta regista quantas Things falharam e termina com estado de saída 1.
  Esse resumo não é registado se a execução parar antes porque o token não pôde
  ser renovado entre dois grupos de eliminações.
- **As falhas de autenticação** (credenciais erradas, fornecedor de identidade
  inacessível, tempo limite, resposta inesperada) são registadas e interrompem a
  execução com estado de saída 1. A descrição do erro do fornecedor não é
  registada, apenas o estado HTTP ou o erro de ligação. O nome de utilizador e a
  palavra-passe são enviados ao fornecedor de identidade em cada execução
  (concessão `password`).
- **Os tempos limite são tratados como os outros erros de pedido, mas não são
  configurados.** A ferramenta não define tempos limite nem novas tentativas
  (aplicam-se os valores predefinidos do aiohttp, incluindo um tempo limite total
  de 5 minutos por pedido). Quando um pedido o excede, o erro é capturado na
  pesquisa (a execução termina com estado de saída 1), em cada `DELETE` (uma
  eliminação falhada, contada e ignorada) e nos pedidos de token (uma
  autenticação ou renovação falhada). O erro de tempo limite não tem descrição,
  pelo que a linha de log pode terminar com um `error:` vazio. Uma falha ao
  terminar a sessão OIDC é apenas um aviso.
- **Os outros erros não são tratados.** Apenas são capturados os erros de cliente
  e os tempos limite do `aiohttp`. Erros como um corpo de resposta que não seja
  JSON válido não são tratados pela ferramenta e não estão cobertos pelas
  mensagens acima.
- **O Ctrl+C é tratado.** No pedido de confirmação conta como recusa (estado de
  saída 1, nada eliminado); durante a pesquisa ou a eliminação cancela a
  execução com `ERROR: Interrupted by the user` e estado de saída 130. Em ambos
  os casos a sessão HTTP é fechada e a sessão OIDC é terminada. As Things já
  eliminadas antes da interrupção não são restauradas.
- **Eliminação sequencial.** As Things são eliminadas um pedido de cada vez, pelo
  que limpezas grandes demoram um tempo proporcional ao número de Things.
- **As permissões são as do utilizador OIDC.** As Things que o utilizador não
  consegue ver não são encontradas, e as que consegue ver mas não eliminar são
  comunicadas como falhadas (ver [Permissões necessárias](#permissões-necessárias)).
- **Não se impedem execuções concorrentes.** Não há bloqueio. A ferramenta
  destina-se a ser executada periodicamente (cron do sistema ou Kubernetes
  CronJob, com `-y`) ou manualmente; o repositório não fornece imagem de
  contentor, Helm chart nem manifesto de CronJob para a mesma.

O estado de saída 0 significa que nenhum `DELETE` falhou; não prova que a
seleção foi a pretendida, pelo que deve verificar o resultado no Ditto depois.

## Estrutura do projeto

```
namespace_eraser/
├── main.py                 # Entry point: orchestrates login, search, confirmation and deletion
├── args.py                 # Command-line parser and arguments (--namespaces, --query, -y/--yes)
├── settings.py             # Settings: config.toml + environment variables
├── oidc.py                 # OIDC login, token refresh and logout (Auth class, Tokens model)
├── ditto.py                # Authenticated HTTP session for the Ditto API
├── search.py               # Ditto things search with cursor (SearchResponse model)
├── confirm.py              # Deletion summary and confirmation prompt
├── delete.py               # Ditto thing deletion, in batches
├── config.toml.example     # Configuration template
├── pyproject.toml          # Project metadata and dependencies
├── uv.lock                 # Locked dependencies
├── .python-version         # Python version (3.13)
├── devenv.nix / devenv.yaml            # Optional devenv environment
└── docs/                   # User and programmer manuals
```

| Ficheiro | Responsabilidade |
| :--- | :--- |
| `main.py` | Ponto de entrada. `main()` limita-se a orquestrar o fluxo: `Auth.login()`, `open_session()`, `find_things()`, `confirm_deletion()` e `delete_all()`, e num `finally` fecha a sessão HTTP e termina a sessão OIDC. Quando executado como script, configura o registo de logs, chama `parse_args()`, valida a configuração com `settings.check()` (imprimindo a mensagem e terminando com estado 1 se falhar) e define o estado de saída (`asyncio.run()` está dentro de um `try`/`except KeyboardInterrupt`: Ctrl+C regista `Interrupted by the user` e dá estado de saída 130). |
| `args.py` | Define o analisador de argumentos `Bulk Things Eraser` (`--namespaces`, `--query` e `-y`/`--yes`), a dataclass `Arguments` e `parse_args()`, que ignora valores em branco e rejeita a ausência de filtros com um erro de utilização (estado de saída 2). |
| `settings.py` | Modelos `Settings` e `OidcSettings`; as variáveis de ambiente têm prioridade sobre o `config.toml` (`CONFIG_FILE`, junto a `main.py`). `Settings.missing()` lista as definições obrigatórias que não estão definidas e `Settings.check()` lança `SettingsError` (mensagem `Missing configuration: ...`) se alguma faltar. Uma instância `settings` ao nível do módulo é criada no momento da importação. |
| `oidc.py` | `get_tokens()` (concessão password), `refresh_token()` (concessão de atualização) e `revoke_tokens()` (logout OIDC, com o melhor esforço); cada uma abre a sua própria sessão HTTP de curta duração. Os erros de ligação e de tempo limite e as respostas de token com campos em falta ou de tipo inesperado (incluindo uma resposta da concessão password sem `refresh_token`) fazem `get_tokens()` e `refresh_token()` devolver `None`. Sobre elas, a classe `Auth` guarda os tokens: `login()`, `headers` (o cabeçalho `Authorization: Bearer`), `ensure_fresh()` (renova o token de acesso quando faltam menos de `MARGIN`, 30 s, e atualiza os cabeçalhos da sessão) e `logout()`. |
| `ditto.py` | `open_session()`: cria a sessão `aiohttp` partilhada apontada para `<base_url>/api/2/` com o cabeçalho do token de acesso. |
| `search.py` | `get_things()`: constrói o corpo do formulário e devolve um `SearchResponse` (lista de `thingId` mais `cursor` opcional), ou `None` se o pedido falhou (erro HTTP, de ligação ou de tempo limite). `find_things()` pesquisa todas as páginas, com `ensure_fresh()` antes de cada página, sem eliminar nada, e devolve `None` se o token não puder ser renovado ou se a pesquisa falhar. |
| `confirm.py` | `confirm_deletion()`: imprime o resumo (até `PREVIEW_SIZE`, 10, identificadores) e pergunta `[y/N]`; recusa quando a entrada não é interativa; durante o pedido repõe o tratador de SIGINT por defeito, pelo que Ctrl+C interrompe de imediato e é tratado como recusa (linha em branco, devolve `False`); com `-y`/`--yes` apenas regista a linha `N thing(s) found, deleting (-y/--yes given)`. |
| `delete.py` | `delete_thing()` / `delete_things()`: um `DELETE` por Thing, com o `thingId` codificado para URL, anunciado com uma linha `Deleting thing <thingId>` enviada de imediato; as falhas (HTTP, de ligação ou de tempo limite) são registadas e contadas, e `delete_things()` devolve quantas falharam. `delete_all()` elimina em grupos de `BATCH_SIZE` (50), com `ensure_fresh()` antes de cada grupo, e devolve o número de falhas, ou `None` se o token não puder ser renovado. |

## Documentação adicional

Os manuais do utilizador e do programador estão em [`docs/`](docs/), em inglês e
em português:

| Documento | Inglês | Português |
| :--- | :--- | :--- |
| Manual do utilizador | [docs/user.md](docs/user.md) | [docs/user_pt.md](docs/user_pt.md) |
| Manual do programador | [docs/programmer.md](docs/programmer.md) | [docs/programmer_pt.md](docs/programmer_pt.md) |

Os diagramas usados pelo manual do programador (diagramas de fluxo de controlo,
de sequência e de dependências) estão em [`docs/figs/`](docs/figs/).

## Adições posteriores ao manual entregue

Em relação aos capítulos do Namespace Remover dos manuais entregues (D2.A), a
versão atual acrescenta:

- **Confirmação.** Num terminal, os comandos desses manuais passam a mostrar um
  resumo do que foi encontrado e a pedir confirmação antes de eliminar; a
  resposta `y` ou `yes` continua.
- **`-y`/`--yes`.** Salta a pergunta. É obrigatória em execução agendada (cron
  ou CronJob) e em qualquer execução sem terminal: sem ela nada é eliminado e o
  estado de saída é 1.
- **Primeiro pesquisar, depois eliminar.** Todas as páginas de resultados são
  pesquisadas antes da primeira eliminação, e as Things são depois eliminadas em
  grupos de 50.
- **Renovação do token.** O token é verificado antes de cada página de pesquisa e
  antes de cada grupo de eliminações, e renovado quando faltam menos de 30
  segundos.
- **Fim de sessão.** Em todos os caminhos de saída depois da autenticação, a
  sessão HTTP é fechada e a sessão OIDC é terminada.
