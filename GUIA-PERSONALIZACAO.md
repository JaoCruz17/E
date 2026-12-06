# Seu My Virtual Office + Ateliê

Esta é uma versão modificada da base My Virtual Office v0.13.1, com editor de layouts, estúdio de personagens e gestão de agentes comunitários escritos separadamente. Não é uma ativação da licença comercial do autor, nem uma reconstrução de todos os recursos comerciais.

## Abrir nesta conversa

1. Abra a prévia **My Virtual Office · Ateliê**.
2. No escritório, clique no botão verde **Ateliê**, na barra de ações inferior.
3. Edite a planta e clique em **Salvar no escritório**.
4. Clique em **Ver escritório**. Se ele já estiver aberto em outra aba, recarregue-a.

Também é possível abrir `/community-editor.html` no mesmo endereço do aplicativo. Links públicos diretos do sandbox podem exigir o acesso autenticado da prévia da conversa.

## O que você pode modificar

- 32 tipos de móveis: adicionar, mover, duplicar e excluir.
- Girar mesas, sofás, bancadas e outros tipos suportados.
- Piso, cores e quatro paletas prontas.
- Cor das paredes; desenhar e remover paredes internas retas.
- Exportar/importar o layout em JSON, baixar PNG e desfazer/refazer.
- Redimensionar a planta, criar áreas de piso e selecionar peças/parede pelo teclado.
- Criar personagens próprios em `/community-studio.html`, guardar na biblioteca, exportar e vincular a agentes.
- Gerenciar agentes em `/openrouter-setup.html`, com busca, modelos de função, duplicação e importação/exportação.

O editor é uma planta esquemática 2D. O resultado visual final usa o renderizador do escritório original, depois de salvo e recarregado. O editor de planta não altera contas nem aparência dos pets. O estúdio separado aplica atributos compatíveis aos personagens disponíveis quando você solicita explicitamente. Roupa, calça e fundo são exclusivos dos retratos comunitários; os limites do escritório original continuam valendo.

## Executar no seu computador

Requisitos: Python 3.10+ (recomendado 3.12+) e Node.js 24 com npm.

Na raiz do projeto:

```bash
python3 -m pip install websockets==17.0.1
npm ci --prefix app/provider-layer --omit=dev --no-audit --no-fund
bash tools/run-community.sh
```

Abra `http://localhost:8090/community-editor.html`.

No Windows PowerShell, após instalar as dependências (troque `python3` por `python` se necessário):

```powershell
$env:VO_STATUS_DIR = "$PWD/vo-data"
$env:VO_PORT = "8090"
python app/server.py
```

Os dados persistem em `vo-data`, que não deve ir ao GitHub. O pacote entregue não contém chaves de licença, tokens nem dados privados do ambiente. As dependências precisam ser instaladas novamente em uma máquina nova.

### Docker

Para executar exatamente esta versão modificada, e não a imagem oficial sem o editor:

```bash
docker build -t my-office-atelie ./app
VO_IMAGE=my-office-atelie docker compose up -d virtual-office
```

**Este build não instala OpenCode e o Compose o desabilita por padrão.** Ele não equivale ao launcher `run-openrouter.sh`: para agentes OpenRouter, prepare uma imagem/instalação com o CLI OpenCode e volumes privados persistentes. O build Docker desta extensão não foi validado no sandbox. Consulte o README original para montagem de volumes e integrações opcionais.

## Levar ao seu GitHub

A publicação no seu GitHub **não foi feita automaticamente**. É preciso estar autenticado na sua própria conta.

1. Crie um fork em https://github.com/eliautobot/my-virtual-office/fork.
2. Clone seu fork no computador (substitua SEU_USUARIO pelo seu usuário real):

```bash
git clone https://github.com/SEU_USUARIO/my-virtual-office.git
cd my-virtual-office
git checkout -b feat/atelie-community-editor
```

3. Extraia o pacote entregue e copie o conteúdo da pasta `my-virtual-office` sobre a pasta do clone, sem apagar o `.git` do seu clone.
4. Revise as mudanças e envie somente os arquivos da extensão:

```bash
python3 tools/package-community.py
git add app/community-editor.html app/community-editor.css app/community-editor.js \
  app/community-catalog.json app/COMMUNITY-EDITOR.md app/community-source.zip \
  app/community-studio.html app/community-studio.css app/community-studio.js \
  app/community-portraits.js app/community-agents.js app/community_agents.py \
  app/community_openrouter.py app/openrouter-setup.html app/openrouter-setup.js \
  app/index.html app/ui-modern.js app/server.py GUIA-PERSONALIZACAO.md OPENROUTER.md \
  tools/run-community.sh tools/run-agents.sh tools/run-openrouter.sh tools/package-community.py \
  tests/test_community_editor.py tests/test_community_agents.py tests/test_community_studio.py \
  tests/test_community_openrouter.py tests/test_v131_agent_permissions.py \
  app/community_team.py app/community-team.js tests/test_community_team.py \
  tests/test_community_team_browser.py .gitignore
git diff --cached --stat
git commit -m "Add independent Atelie editor, character studio and agent hub"
git push -u origin feat/atelie-community-editor
```

5. No seu GitHub, abra um Pull Request dessa branch para a branch principal **do seu fork**.

Não envie `vo-data`, `.env`, arquivos `.key`, tokens ou dados de provedores. O código mantém a AGPL-3.0 original e os avisos de terceiros. Esta extensão é distribuída sob AGPL-3.0-or-later. Preserve os avisos e disponibilize o código-fonte correspondente aos usuários quando aplicável; a versão servida oferece um pacote de fonte no link Sobre do editor.

## Arquivos para personalizar

- `app/community-editor.css`: cores, tipografia e organização da interface nova.
- `app/community-editor.html`: textos e controles do editor.
- `app/community-editor.js`: desenho da planta, interações, importação/exportação e salvamento.
- `app/community-catalog.json`: dimensões do catálogo, derivadas do manifesto publicado em `app/game.js`.
- `app/index.html`: atalhos Ateliê e Configurar IA · OpenRouter na barra original, também no celular.
- `app/ui-modern.js`: atalhos E para Ateliê e G para a configuração OpenRouter.
- `app/community-studio.{html,css,js}` e `community-portraits.js`: estúdio e renderizador próprio.
- `app/community-agents.js`, `community_agents.py` e `openrouter-setup.{html,js}`: equipe e conexão.
- `app/community_openrouter.py`: validação/configuração privada do OpenRouter.
- `app/community_team.py` e `community-team.js`: coordenação sequencial de 2–4 agentes, síntese, limites e histórico privado.
- `app/server.py`: rotas das extensões e autorização de gerenciamento.

O sistema original de ativação e os limites comerciais não foram modificados. O modo `VO_ARENA_PREVIEW=1` retira os bloqueios de iframe somente para a prévia desta conversa. **Não ative essa opção em produção.** Configure passcode e acesso privado conforme o README do autor antes de expor um escritório que controla agentes reais.

## Testes e pacote de fonte

```bash
python3 -m pip install playwright
python3 -m playwright install --with-deps chromium
python3 tests/test_community_editor.py
python3 tests/test_community_openrouter.py
python3 tests/test_community_agents.py
python3 tests/test_community_studio.py
python3 tests/test_community_team.py
python3 tests/test_community_team_browser.py
python3 tools/package-community.py
```

Os testes iniciam um servidor temporário e usam dados isolados: catálogo, inclusão/exclusão, desfazer/refazer, rotação, duplicação, movimento, paleta, parede, salvamento e recarga, preservação dos agentes/branches/pet, conflito entre janelas, exportação/importação, rejeição de arquivo inválido e interface móvel.

Execute o empacotador dentro de um checkout/fork Git; ele não funciona diretamente na extração sem `.git`. Ele usa somente arquivos rastreados pelo Git e uma lista explícita de adições da extensão, sem `.git`, dados privados ou dependências. Após novas mudanças, execute-o novamente antes de distribuir ou servir a fonte.
