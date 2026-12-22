# Namespace Remover

O Namespace Remover (a pasta do projeto e o pacote Python chamam-se
`namespace_eraser` / `namespace-eraser`, e o `--help` mostra o nome
**Bulk Things Eraser**; todos estes nomes referem-se à mesma ferramenta) é um
utilitário de linha de comandos que elimina em massa
[Eclipse Ditto](https://www.eclipse.org/ditto/)
Things de uma instância Ditto. Autentica via OIDC (password grant),
procura Things que correspondam a um namespace e/ou a uma consulta
[Filtro RQL](https://www.eclipse.org/ditto/basic-rql.html),
pede confirmação e elimina-as, com paginação automática e atualização de token.

É útil para limpar entidades órfãs ou desatualizadas (ex.: sinais de trânsito
estáticos ou barreiras de segurança) que não possuem o atributo de ciclo de vida
`expiry_ts` e que, por isso, não podem ser recolhidas pelo mecanismo de expiração
normal.

> **_AVISO:_** A eliminação é **permanente e não pode ser anulada**: não existe
> modo dry-run nem forma de anular. Antes de eliminar, o programa lista o que
> encontrou e pede confirmação, mas com `-y`/`--yes` não há qualquer
> confirmação. `--namespaces` sem `--query` elimina **todas** as Things desses
> namespaces, e `--query` sem `--namespaces` atua sobre todos os namespaces que o
> utilizador OIDC configurado pode ver. Verifique o filtro previamente e faça uma
> cópia de segurança se os dados forem importantes.

## Pré-requisitos

Antes de utilizar o Namespace Remover, certifique-se de que tem:

| Requisito | Versão/Detalhes |
| --------- | --------------- |
| Python | 3.13 ou superior |
| Eclipse Ditto | Uma instância com o módulo Things-Search ativado e acessível por HTTPS (HTTP simples apenas para testes locais) em `<base_url>/api/2/` |
| Credenciais OIDC | Um utilizador Keycloak com acesso `password` grant ao cliente Ditto (o cliente é usado sem segredo) |
| Ambiente virtual Python | Um ambiente virtual configurado, usando `uv` ou qualquer outro sistema compatível com PEP-518 |
| Acesso de rede | Da máquina onde o programa corre até ao `base_url` |

### Permissões necessárias

O utilizador OIDC é a identidade com que o Ditto avalia cada pedido. Tem de
poder ler as Things que devem ser encontradas (a pesquisa só devolve as Things a
que o utilizador tem acesso) e eliminá-las (as políticas do Ditto têm de
conceder ao utilizador acesso de escrita a cada Thing, e o utilizador tem de
estar autorizado a usar as APIs Things-Search e Things). As Things que o
utilizador não consegue ver nunca são devolvidas pela pesquisa e, por isso,
nunca são eliminadas. Uma Thing que o utilizador consegue ver mas não eliminar
faz com que seja registado um erro, e o programa continua com a Thing seguinte.

---

## Instalação

```bash
cd namespace_eraser
uv sync
```

O `uv sync` cria o ambiente virtual `.venv` e instala as dependências
(`aiohttp` e `pydantic-settings`, entre outras) a partir de `uv.lock`. Depois,
crie o ficheiro de configuração a partir do exemplo fornecido:

```bash
cp config.toml.example config.toml
```

O `config.toml` contém credenciais. Não o submeta no controlo de versões.

---

## Configuração

O Namespace Remover é configurado através de um ficheiro `config.toml` colocado na
raiz do projeto (onde `main.py` se encontra), independentemente do diretório a
partir do qual o programa é lançado. O ponto de partida é o ficheiro
`config.toml.example` fornecido. O `config.toml` é a forma recomendada de
configurar o programa; as variáveis de ambiente são a alternativa. A estrutura é a seguinte:

| Definição | Tipo | Predefinição | Descrição |
| --------- | ---- | ------------ | ----------- |
| `base_url` | URL | `""` (obrigatória) | URL base da instância Eclipse Ditto, com esquema e sem barra final (ex.: `https://ditto.example.com`). É utilizado tanto para o endpoint de token OIDC como para a API Ditto. |
| `[oidc]` | Objeto | — | Credenciais de autenticação OIDC. Ver abaixo. |

### Objeto OIDC

| Definição | Tipo | Predefinição | Descrição |
| --------- | ---- | ------------ | ----------- |
| `realm` | Cadeia de caracteres | `""` (obrigatória) | Realm do Keycloak a que o utilizador pertence. |
| `username` | Cadeia de caracteres | `""` (obrigatória) | Nome de utilizador OIDC. |
| `password` | Cadeia de caracteres | `""` (obrigatória) | Palavra-passe OIDC. |
| `client_id` | Cadeia de caracteres | `""` (obrigatória) | ID do cliente OIDC. |
| `scope` | Cadeia de caracteres | `"openid"` | Âmbito OIDC a solicitar. O valor predefinido `openid` é suficiente para a maioria das configurações. |

`base_url`, `oidc.realm`, `oidc.username`, `oidc.password` e `oidc.client_id`
são obrigatórias. Se alguma estiver em falta (nem no `config.toml` nem numa
variável de ambiente), o programa termina com estado de saída 1 e uma mensagem
como:

```
Missing configuration: base_url, oidc.realm. Set them in config.toml (next to main.py) or via environment variables.
```

### Exemplo de `config.toml`

```toml
base_url = "https://ditto.example.com"

[oidc]
realm = "my-realm"
username = "my-user"
password = "s3cret"
client_id = "ditto"
# scope = "openid"   # opcional, predefinido como "openid"
```

---

## Argumentos de CLI

O programa aceita os seguintes argumentos de linha de comandos:

| Argumento | Tipo | Descrição |
| -------- | ---- | ----------- |
| `--namespaces` | Lista de cadeias de caracteres (zero ou mais) | Namespace(s) pelos quais filtrar. Apenas as Things cujo `thingId` corresponda a algum destes namespaces serão eliminadas. Se não for fornecido `--query`, **todas** as Things nos namespaces especificados serão eliminadas. |
| `--query` | Cadeia de caracteres | Uma string de filtro [Ditto RQL](https://www.eclipse.org/ditto/basic-rql.html). Apenas as Things que correspondam ao filtro serão eliminadas. Quando combinado com `--namespaces`, é utilizada a interseção de ambos os critérios. Se `--namespaces` não for fornecido, atua sobre todos os namespaces que o utilizador OIDC pode ver. |
| `-y`, `--yes` | Flag | Salta a confirmação interativa e elimina de imediato as Things correspondentes, sem resumo. Obrigatório quando o programa não é executado a partir de um terminal interativo (ex.: a partir do cron). |

> **_NOTA:_** É necessário pelo menos um de `--namespaces` e `--query`. Se
> nenhum for fornecido, o programa não elimina nada: termina com um erro de
> utilização (estado de saída 2) antes de contactar o fornecedor de identidade
> ou o Ditto. Um valor vazio ou em branco (`--namespaces` sem valores,
> `--query ""`) conta como não fornecido; por exemplo, `--namespaces example --query ""`
> elimina todas as Things de `example`.

---

## Fluxo de execução

O programa segue esta sequência de operações:

1. **Autenticar** — Realiza um OIDC password grant contra `<base_url>/auth/realms/<realm>/protocol/openid-connect/token` para obter um token de acesso e um token de atualização. Se falhar, o programa termina com estado de saída 1.
2. **Pesquisar** — Envia um pedido POST para `<base_url>/api/2/search/things` com os namespaces e/ou consulta de filtro fornecidos. A resposta contém uma lista de valores `thingId` e, se existirem mais resultados, um cursor para paginação. Se a pesquisa falhar, o programa termina com estado de saída 1 e nada é eliminado.
3. **Paginar** — Se um cursor foi devolvido, repete o passo 2 com o cursor até não restarem mais resultados. **Todas as páginas são pesquisadas antes de ser eliminado o que quer que seja**, e os identificadores encontrados ficam guardados em memória. Se nenhuma Thing for encontrada, o programa termina com estado de saída 0 sem perguntar nada.
4. **Confirmar** — A menos que tenha sido indicado `-y`/`--yes`, o programa imprime um resumo e pede confirmação (ver [Confirmação](#confirmação)). Se a eliminação não for confirmada, nada é eliminado.
5. **Eliminar** — Envia um pedido DELETE para cada `thingId` encontrado para `<base_url>/api/2/things/<thingId>`, um de cada vez, em grupos de 50. Um DELETE que falhe é registado e o programa passa à Thing seguinte.
6. **Atualizar** — Antes de cada página de pesquisa (incluindo a primeira) e antes de cada grupo de 50 eliminações, verifica se ao token de acesso faltam menos de 30 segundos para expirar. Se sim, atualiza o token utilizando o token de atualização armazenado antes de continuar. Se o token não puder ser renovado, o programa termina com estado de saída 1; se isto acontecer entre dois grupos de eliminações, as Things já eliminadas continuam eliminadas e as restantes não são eliminadas.
7. **Terminar** — Qualquer que seja o resultado depois de autenticado (sucesso, erro, aborto ou interrupção com Ctrl+C), a sessão HTTP é fechada e a sessão OIDC é terminada com um pedido a `<base_url>/auth/realms/<realm>/protocol/openid-connect/logout`, que invalida o token de atualização. Se este pedido falhar, é apenas mostrado um aviso.

### Confirmação

A menos que seja indicado `-y`/`--yes`, depois da pesquisa o programa imprime o
número de Things encontradas, os filtros e até 10 identificadores de exemplo, e
pergunta se deve continuar:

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

Se houver mais de 10 Things, a lista termina com `... and N more`. Apenas com
`--query`, a linha `namespaces` mostra `(all)`; apenas com `--namespaces`, a
linha `query` mostra `(none)`.

- Só `y` ou `yes` (com qualquer capitalização) continua. Qualquer outra
  resposta, uma resposta vazia (Enter) ou o fim da entrada interrompe com
  `Aborted, nothing was deleted` e estado de saída 1. Ctrl+C no pedido
  interrompe-o de imediato (sem esperar por Enter) e conta como recusa: é
  impressa uma linha em branco e o programa aborta como acima (estado de saída
  1, nada eliminado, logout OIDC feito).
- Se a entrada não for um terminal interativo (cron, CI, pipe, `< /dev/null`) e
  `-y`/`--yes` não tiver sido indicado, o programa imprime o resumo, indica que
  é necessária confirmação e termina com estado de saída 1 sem eliminar nada.
  Em scripts, indique sempre `-y`/`--yes`.
- Com `-y`/`--yes` não é impresso resumo: o programa apenas regista
  `N thing(s) found, deleting (-y/--yes given)` e elimina de imediato.

---

## Utilização

### Utilização básica

Eliminar todas as Things num único namespace:

```bash
uv run main.py --namespaces example
```

Eliminar Things em vários namespaces:

```bash
uv run main.py --namespaces example org.other
```

Eliminar Things que correspondam a uma consulta de filtro dentro de um namespace:

```bash
uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")'
```

Eliminar Things que correspondam a uma consulta de filtro em todos os namespaces (utilizar com cuidado):

```bash
uv run main.py --query 'like(thingId,"*test*")'
```

Eliminar sem pedir confirmação (para scripts e cron; não há resumo nem
possibilidade de interromper):

```bash
uv run main.py --namespaces example --query 'eq(attributes/type,"road_sign")' -y
```

Coloque a expressão RQL entre aspas para que a shell não interprete os
parêntesis nem as aspas.

### Saída

O programa escreve as mensagens de log `INFO`, `WARNING` e `ERROR` no erro padrão,
no formato `LEVEL: message`. O resumo e o pedido de confirmação, e uma linha
`Deleting thing <thingId>` por cada Thing, são escritos na saída padrão.
Esta última é impressa mesmo antes do pedido DELETE, pelo que aparece também
para as Things cuja eliminação falha a seguir.

Exemplos de mensagens (erro padrão):

```
INFO: No things found, stopping
INFO: Aborted, nothing was deleted
ERROR: Interrupted by the user
WARNING: The token is about to expire. Renewing the token
ERROR: failed to delete thing example:sign-002 with error: 403, message='Forbidden', url='https://ditto.example.com/api/2/things/example:sign-002'
ERROR: 1 thing(s) could not be deleted
ERROR: Could not authenticate, stopping
ERROR: Stopping, nothing was deleted
```

### Estado de saída

| Estado | Significado |
| ------ | ----------- |
| `0` | A execução terminou e nenhum DELETE falhou (inclui "No things found"). |
| `1` | Configuração em falta; a autenticação falhou; a renovação do token falhou; a pesquisa falhou (nada foi eliminado); a eliminação não foi confirmada, ou a entrada não é um terminal interativo e `-y`/`--yes` não foi indicado (nada foi eliminado); ou pelo menos um DELETE falhou (comunicado no fim, depois de todas as Things serem processadas). Ctrl+C no pedido de confirmação também dá 1. |
| `2` | Erro de utilização: não foi indicado nem `--namespaces` nem `--query` (ou ambos estão vazios), ou um argumento é inválido. Não é eliminado nada. |
| `130` | Interrompido com Ctrl+C durante a pesquisa ou a eliminação (`ERROR: Interrupted by the user`; sem traceback). As Things já eliminadas continuam eliminadas; a sessão HTTP é fechada e a sessão OIDC é terminada. |

---

## Configuração por variáveis de ambiente

Uma vez que o projeto utiliza [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/),
todos os campos do `config.toml` podem ser substituídos através de variáveis de ambiente, que têm
prioridade sobre o ficheiro. Os campos
aninhados utilizam dois underscores (`__`) como delimitador.

| Variável de ambiente | Campo correspondente |
| ------------------- | ------------------- |
| `BASE_URL` | `base_url` |
| `OIDC__REALM` | `oidc.realm` |
| `OIDC__USERNAME` | `oidc.username` |
| `OIDC__PASSWORD` | `oidc.password` |
| `OIDC__CLIENT_ID` | `oidc.client_id` |
| `OIDC__SCOPE` | `oidc.scope` |

Exemplo:

```bash
BASE_URL="https://ditto.example.com" \
OIDC__REALM="my-realm" \
OIDC__USERNAME="admin" \
OIDC__PASSWORD="s3cret" \
OIDC__CLIENT_ID="ditto" \
uv run main.py --namespaces example
```

---

## Notas de execução

```bash
uv run main.py --namespaces example
```

Ou, dentro do ambiente virtual criado pelo `uv sync`:

```bash
python main.py --namespaces example
```

O ficheiro `config.toml` deve estar no diretório raiz do projeto (junto de
`main.py`). As substituições por variáveis de ambiente podem ser usadas adicionalmente ou
em vez do ficheiro de configuração.

O programa faz uma única execução e termina. Pode ser executado periodicamente,
como tarefa cron do sistema ou Kubernetes CronJob, ou manualmente. Num script ou
numa execução agendada (sem terminal), indique `-y`/`--yes`, caso contrário não
elimina nada e termina com estado de saída 1. O repositório não fornece um
manifesto de CronJob.

---

## Adições posteriores ao manual entregue

Em relação ao capítulo do Namespace Remover do Manual do Utilizador entregue
(D2.A, capítulo 12), a versão atual acrescenta:

- **Confirmação.** Num terminal, os comandos desse manual passam a mostrar um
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
