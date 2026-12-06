# OpenRouter + OpenCode no escritório

A extensão usa OpenCode CLI 1.19.6 como executor de agentes e OpenRouter como provedor dos modelos. Não depende do login do Codex.

## Nesta conversa

1. Abra a prévia na porta 8090.
2. Clique em **Agentes e IA**, na barra de ações inferior, e abra a aba **Conexão IA**.
3. Crie uma chave em https://openrouter.ai/settings/keys, preferencialmente exclusiva para este escritório e com limite de gasto.
4. Cole a chave somente no campo protegido da tela, não na conversa.
5. Escolha um modelo no catálogo consultado ao vivo. São listados apenas modelos que anunciam suporte a ferramentas; disponibilidade, limites e qualidade variam.
6. Confira os preços apresentados e clique em **Validar chave e salvar**.
7. Volte ao escritório, recarregue e abra o chat de **OpenCode Main**.

A validação usa GET https://openrouter.ai/api/v1/key. Não faz uma geração. Isso confirma a validade da chave, mas não garante saldo, permissões ou disponibilidade para todo modelo. O primeiro envio ao agente usa tokens e pode gerar cobrança. Para interromper o uso, revogue a chave nas configurações do OpenRouter.

## Credenciais e limites iniciais

A chave fica em `$HOME/.local/share/vo-openrouter/openrouter.key` com permissão 0600, fora do projeto e dos arquivos ZIP. O OpenCode usa uma referência `{file:...}` no arquivo de configuração; a chave não é devolvida ao navegador, gravada em localStorage nem incluída no repositório. Não publique a pasta privada. O navegador continua com a chave no campo enquanto houver uma falha de validação; após salvar com sucesso, o campo é limpo.

Neste ambiente temporário, o conteúdo de `.local`, as dependências e os processos não são preservados entre todas as sessões. Pode ser necessário reinstalar o runtime e inserir novamente a chave. Para uso permanente, instale em computador ou servidor seu e proteja as pastas privadas.

No primeiro teste, shell, gravação e acesso a diretórios externos são bloqueados pelas permissões do OpenCode. Leitura, busca de arquivos e busca textual ficam permitidas no contexto de trabalho. Isso é uma restrição do aplicativo, não uma sandbox de sistema operacional; para isolamento forte, use um contêiner/usuário dedicado e limite os volumes. Não dê ao agente acesso a arquivos privados desnecessários.

## Instalação local

Requisitos: Python 3.10+ e Node.js 24 com npm.

```bash
python3 -m pip install websockets==17.0.1
npm ci --prefix app/provider-layer --omit=dev
npm install -g opencode-ai@1.19.6
bash tools/run-openrouter.sh
```

Abra http://localhost:8090/openrouter-setup.html e faça a conexão. O espaço de trabalho inicial é `vo-data/openrouter-workspace`. Campos de modelo já fixados em agentes personalizados prevalecem sobre o modelo global; a configuração desta tela se destina inicialmente ao agente Main.

## Código e testes

- `app/community_openrouter.py`: catálogo, validação da chave e escrita privada de configuração.
- `app/openrouter-setup.html` / `.js`: formulário de configuração, sem armazenamento da chave no navegador.
- `tools/run-openrouter.sh`: inicia o escritório com o provedor OpenCode habilitado e o Codex desabilitado.
- `tests/test_community_openrouter.py`: sete testes offline, com credenciais falsas; nenhuma chamada paga.

```bash
python3 tests/test_community_openrouter.py
python3 tools/package-community.py
```

O código novo é distribuído sob AGPL-3.0-or-later, mantendo a licença e os avisos da base. A opção `VO_ARENA_PREVIEW=1` é exclusiva da incorporação na prévia: não a habilite em produção. Configure o passcode do escritório e acesso privado antes de expor agentes reais em uma rede.

## Central unificada: Agentes e IA

A rota `/openrouter-setup.html` agora é uma central com duas abas. **Agentes** lista os agentes OpenCode e permite criar e editar agentes gerenciados: nome, ID fixo, ícone emoji, função, instruções e modelo. O ID não pode ser alterado após criar. O ícone é um identificador textual; ele não modifica a arte do personagem. **Conexão IA** mantém o formulário protegido da chave e do modelo padrão. O atalho G abre a central.

Um agente pode herdar o modelo padrão ou fixar um modelo do catálogo com suporte a ferramentas. O Main permanece gerenciado pela configuração nativa; agentes externos não gerenciados só são listados nesta tela. Não há exclusão, troca de mesa nem personalização de personagem na central nova. Não é obrigatório conectar uma chave para preparar agentes, mas as respostas reais exigem a conexão válida. Criar e editar não fazem geração nem ativam comunicação entre agentes.

A central não altera limites da licença original: a demo continua exibindo até três agentes. Alterações aparecem após recarregar o escritório; use uma nova conversa para aplicar as instruções de um agente editado. As permissões iniciais de leitura continuam compartilhadas pela configuração OpenCode.

Código novo: `app/community_agents.py` e `app/community-agents.js`. Endpoints GET/POST `/api/community/agents` ficam atrás do controle de acesso e a escrita é exclusiva de pessoas autorizadas; não aceitam caminhos de diretório arbitrários. Teste isolado: `python3 tests/test_community_agents.py`.
