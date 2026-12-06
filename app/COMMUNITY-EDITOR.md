# Ateliê — módulos comunitários independentes

Implementações próprias sob **AGPL-3.0-or-later**, adicionadas em 30/11/2026. Mantêm-se os créditos e avisos de terceiros do My Virtual Office, de eliautobot. Veja LICENSE na raiz do projeto.

Esta versão oferece três módulos conectados: **editor de escritório**, **personagens** e **gestão de agentes**. Eles não ativam o editor/Agent Studio comercial, não modificam recibos ou verificações de licença e não alteram o limite de personagens exibidos pelo escritório original. Não há promessa de paridade com todos os recursos comerciais.

## 1. Editor de escritório

Abra `/community-editor.html` ou **Ateliê** no escritório.

### Ferramentas

- Catálogo pesquisável de 32 tipos de móveis.
- Adição por clique/toque ou por teclado: escolha um móvel no catálogo, foque o mapa e pressione Enter para colocá-lo no centro.
- Lista de todos os objetos e paredes para seleção sem ponteiro. Ao escolher um objeto, o foco vai ao mapa: setas movem; Shift + seta ajusta 1 px; R gira tipos compatíveis; Delete exclui; Esc sai da ferramenta.
- Arraste com mouse/toque, duplicação e edição numérica de coordenadas.
- Dimensões da planta entre 200 e 4000 px; não reposiciona automaticamente peças e paredes que ficarem fora da área. Revise antes de salvar ou desfaça.
- Piso geral, cores, materiais e quatro paletas.
- Áreas retangulares de piso, em unidades de grade de 40 px, usando material/cores escolhidos.
- Paredes internas horizontais/verticais por dois cliques ou coordenadas de grade.
- Grade, encaixe, zoom, desfazer/refazer de até 60 estados.
- Exportação PNG da vista atual e importação/exportação JSON do documento de layout.
- Validação de estruturas aninhadas e restauração do documento anterior se a adoção/renderização de um arquivo falhar.
- Salvamento explícito na API `/api/office-config`, com revisão `X-VO-Base-Rev`; conflito devolve HTTP 409 sem sobrescrever outra janela.

Editar móveis, piso ou paredes preserva agentes, branches, pet e a biblioteca comunitária. **Importar um layout substitui o documento inteiro em edição**, incluindo esses campos, e só altera o servidor quando Salvar é pressionado. Exporte um backup antes.

A planta é esquemática 2D; não é o renderizador 3D do original. Não valida circulação, colisões ou sobreposições. Aplicar o piso inteiro remove áreas de piso existentes; Desfazer recupera. Recarregue o escritório original para ver as mudanças salvas.

## 2. Estúdio de personagens

Abra `/community-studio.html`, o link **Personagens** no Ateliê/central, ou **Personagem** no cartão de um agente.

### Criação e biblioteca

- Renderizador 2D novo: `community-portraits.js`. Não carrega sprites nem código de desenho do estúdio comercial.
- Nome, cores de pele/cabelo/roupa/calça/olhos/fundo, cinco cortes de cabelo e óculos.
- Prévia instantânea, sorteio de aparência e download PNG.
- Biblioteca com até 200 personagens, salva em `office-config.json → communityCharacters`, versão 1.
- Criar, editar, excluir e importar/exportar a biblioteca. JSON inválido não substitui a biblioteca existente.
- **Exportar personagem** guarda também o rascunho atual, inclusive após um conflito de revisão. **Exportar biblioteca** exporta somente os personagens já salvos.
- Vínculo opcional por perfil OpenCode: o retrato aparece na central Agentes e IA. Apenas um personagem por perfil; o vínculo não cria agente nem inicia IA.
- Confirmação antes de descartar rascunho e proteção contra saída acidental quando suportada pelo navegador.

### Aplicar ao escritório original

A seção **Usar no escritório original** lista os agentes retornados pela API normal do escritório e salva apenas atributos compatíveis de aparência: pele, cabelo, olhos e óculos. Outros atributos anteriores são preservados.

**Roupa, calça e fundo são exclusivos do retrato comunitário.** O desenho e as proporções no escritório original são diferentes. Essa ação não ativa a interface comercial nem amplia a exibição de agentes. Recarregue o escritório após aplicar.

A biblioteca compartilha a revisão do documento de layout. Se outra janela salvar antes, o estúdio rejeita a gravação: exporte o personagem em edição e recarregue. Não há autosave nem sincronização ao vivo entre abas.

## 3. Gestão de agentes e conexão IA

Abra `/openrouter-setup.html` ou **Agentes e IA** no escritório.

- Listar/criar/editar agentes OpenCode gerenciados: nome, função, instruções, modelo e ícone.
- Buscar por nome, função ou ID.
- Modelos de função **Pesquisador**, **Revisor** e **Planejador** preenchem um rascunho; revise antes de salvar.
- Duplicar um agente preenche um novo formulário com outro ID; não cria nada automaticamente.
- Exportar formulário e importar configuração JSON como rascunho; o servidor continua validando campos, ID único e modelo ao salvar.
- Retrato próprio quando há personagem vinculado; acesso direto ao estúdio pelo cartão.
- Abas com setas, Home/End e estado/foco coerentes.
- Avisos antes de descartar alterações e preservação do formulário se o salvamento falhar.
- Aba Conexão IA configura OpenRouter com validação da chave e catálogo. O banner da central atualiza após salvar.

O Main é nativo e protegido de edição por esta central. Não existe exclusão destrutiva de agentes nesta implementação. Agentes não iniciam conversas sozinhos. A aba **Trabalho em equipe** executa um fluxo compartilhado quando você autoriza; veja abaixo. Cadastrar nomes/personagens não comprova autenticação nem geração real de IA.

A integração usa **OpenCode como executor e OpenRouter como acesso aos modelos**. O manual `OPENROUTER.md` explica instalação, custos e arquivos privados. Permissões iniciais são restritas; configurações anteriores são preservadas. Permissões de aplicativo não substituem sandbox de sistema operacional.

## 4. Trabalho em equipe

Abra **Agentes e IA → Trabalho em equipe** (`/openrouter-setup.html#team`).

1. Cadastre pelo menos dois agentes e configure uma chave/modelo OpenRouter na Conexão IA.
2. Escolha de **2 a 4 participantes distintos**, na ordem desejada. O primeiro é o coordenador.
3. Descreva a tarefa e escolha o limite de saída por chamada: 512, 768, 1536 ou 2048 tokens.
4. Leia o aviso de custos, marque a autorização e clique **Iniciar equipe**.
5. Cada participante recebe a tarefa e as contribuições anteriores. Ao final, o coordenador volta para uma síntese: **3 a 5 chamadas**, sem ciclos ou repetição automática.
6. Leia as contribuições, a resposta final e exporte o resultado se quiser guardá-lo fora do servidor.

### Execução e privacidade

- O coordenador usa **diretamente a API de chat do OpenRouter**, com os modelos e instruções dos perfis OpenCode cadastrados. Não inicia sessões CLI, não acessa arquivos/terminal, não fornece ferramentas nem interfere nas conversas individuais.
- Os perfis gerenciados usam suas instruções cadastradas. O Main utiliza sua função e o modelo padrão; este fluxo não carrega arquivos de instruções do workspace.
- As respostas anteriores são repassadas como dados de contexto, não como novos comandos de sistema. O fluxo não aceita delegações, URLs de API ou ferramentas inventadas por um modelo.
- Há uma execução de equipe por servidor. Ela continua se você fechar a página; ao voltar, a interface consulta a execução ativa.
- **Parar** marca a execução e impede a próxima chamada. Uma chamada já enviada ainda pode retornar/ser cobrada; não há garantia de cancelamento do lado do provedor. Seu resultado parcial, quando recebido, fica preservado.
- Falha de rede, saldo, modelo ou escrita interrompe o fluxo; não há nova tentativa automática. O mesmo ID não é reenviado enquanto está no histórico (proteção contra duplo clique/resposta perdida).
- Timeout de rede por chamada: 90 s; limite entre etapas: 10 min para a equipe. Não é uma garantia de tempo total em toda condição de rede.
- Cada saída armazenada/compartilhada tem até 8000 caracteres. Respostas limitadas pelo modelo ou pelo limite de caracteres são marcadas como truncadas. Contribuições e síntese devem ser revisadas por você.
- Tarefas e respostas das **20 execuções mais recentes** ficam em `VO_STATUS_DIR/community-team/`, com diretório privado e arquivos 0600. Nenhuma credencial ou instrução de perfil é incluída no arquivo de execução. Não envie senhas ou dados sensíveis no texto.
- O histórico só é acessível a quem pode gerenciar o escritório; token de agente não pode consultar, iniciar ou parar equipes. Origem externa é bloqueada nas escritas.
- Após reinício do servidor, execuções incompletas são marcadas como interrompidas. Não são retomadas nem cobradas novamente automaticamente.

**O limite de tokens se refere à saída solicitada por chamada, não ao gasto em dinheiro.** Contexto de entrada e raciocínio podem gerar custos conforme o modelo. Use uma chave com limite de gasto no OpenRouter; não envie a chave pela conversa. Nenhum preço/custo total é garantido por esta interface.

### Limites do fluxo

É uma cadeia sequencial de contribuições + síntese, não uma rede autônoma de agentes, planejamento dinâmico, navegação web ou pesquisa comprovada. Os agentes só trabalham com a tarefa e o contexto textual recebido. A integração não altera licença ou limites do escritório original.

## Testes e implementação

- `tests/test_community_editor.py`: regressões do editor e proteção de layout.
- `tests/test_community_agents.py`: gestão, persistência, origem, IDs, rascunhos e estado de conexão.
- `tests/test_community_openrouter.py`: validação/configuração privada, preservação e falhas de escrita com chaves fictícias.
- `tests/test_community_team.py`: coordenador, limites, parada, falhas, histórico, idempotência, privacidade e payload fixo sem ferramentas.
- `tests/test_community_team_browser.py`: API/orquestrador reais com completions falsas; fluxo completo, compartilhamento, consentimento, CSRF, bloqueio de token de agente e recuperação de resposta perdida.
- `tests/test_community_studio.py`: renderizador próprio, biblioteca, PNG/JSON, importação inválida, aplicação de aparência, conflito, integração de retratos, templates, duplicação e novas ferramentas de planta.

Os testes mutantes usam servidores e diretórios temporários. Não exigem conta de IA nem fazem geração paga. Os testes de navegador exigem Playwright Python e Chromium; os scripts `tests/tools/fake-*` precisam ser executáveis conforme os modos registrados no Git.

## Fonte e instalação

[Baixar o código-fonte desta versão](community-source.zip)

O pacote público contém fontes e avisos de licença, não credenciais, dados privados ou dependências instaladas. O empacotador atual deve ser executado em checkout Git. O guia `GUIA-PERSONALIZACAO.md` lista os módulos a publicar e as limitações do Docker; extrair o ZIP não instala automaticamente Node, OpenCode, provedores ou credenciais.
