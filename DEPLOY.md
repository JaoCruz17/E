# Deploy de demonstração: Render + Vercel

Arquitetura escolhida: **escritório completo no Render**, com API, login e terminal na mesma origem. **Vercel serve apenas a página de entrada** com links. Não colocar o Python/SQLite em funções serverless da Vercel. Não é necessário abrir CORS nem compartilhar cookies entre domínios.

## Avisos do modo gratuito

- `render.yaml` solicita `plan: free`, sem disco ou recurso pago. Verifique a disponibilidade/condições do plano no painel antes de confirmar. Não aceite upgrade automaticamente.
- O sistema de arquivos é efêmero: carteira SQLite, sessões e configurações podem ser apagadas ao reiniciar, redeployar ou recriar a instância. A carteira cloud é nova e independente da prévia local; nenhum banco privado é enviado ao GitHub.
- O serviço pode hibernar. Enquanto estiver suspenso, não atualiza cotações nem verifica liquidações. Ao acordar, só consegue retomar posições que ainda existirem no armazenamento.
- Não cadastre chaves de IA, corretora, dados pessoais ou agentes com ferramentas sensíveis nesta demonstração.
- Não há ordens reais ou resgate on-chain. Hospedar o escritório não instala nem conecta automaticamente OpenClaw/Hermes, navegadores ou serviços locais do seu computador.
- Acesso simultâneo compartilha a mesma carteira da instância, não há uma conta financeira por visitante.

## 1. Render — backend e escritório

1. Entre no Render e conecte o repositório `JaoCruz17/E` pela sua conta.
2. Use **New → Blueprint**, escolha esse repositório e a branch `main`. O arquivo `render.yaml` fica na raiz.
3. Informe `OFFICE_DEMO_PASSCODE` no campo de variável secreta do Render: use uma senha exclusiva de **12 a 200 caracteres**. Não coloque no código, GitHub, URL, logs ou chat.
4. Confirme que é um Web Service Docker no plano gratuito, **sem disco pago**, e aplique o Blueprint. Se o plano gratuito não estiver disponível para sua conta/região, interrompa; não contrate outro sem decidir.
5. Aguarde o build. Copie a URL HTTPS **real** que aparecer no painel; nenhum domínio foi reservado por este código.
6. Abra a URL e confirme que a tela de login aparece antes do escritório. Entre com a senha definida no painel e abra **Terminal**.

O Dockerfile existente em `app/Dockerfile` instala Python, Node e dependências do provider layer. O comando cloud é `python3 /app/start-render.py`. O bootstrap lê `PORT` do Render e define `VO_PORT`; inicializa o controle de acesso antes de abrir o servidor. **Sem senha válida, o processo falha fechado**. A senha é removida do ambiente do processo antes de iniciar o servidor e fica persistida só como hash pelo mecanismo de acesso existente. Mudanças dessa senha via painel passam a valer ao reiniciar a instância.

Health check: `GET /health`. Essa rota é pública por desenho; não use sua resposta como teste de autenticação. Confira também que `GET /api/polyweather/wallet` sem sessão não revela a carteira e que a home exige login.

Se configurar manualmente em vez de Blueprint:

- Runtime: Docker; Root Directory: vazio (raiz do repositório).
- Dockerfile Path: `./app/Dockerfile`; Docker Build Context: `./app`.
- Docker Command: `python3 /app/start-render.py`.
- Health Check Path: `/health`.
- Variáveis: as de `render.yaml`; `PORT` é fornecida pela plataforma.

## 2. Vercel — página de entrada

1. Entre na Vercel, escolha **Add New → Project** e importe o mesmo repositório.
2. Root Directory: raiz do repositório. Framework: **Other**. A configuração `vercel.json` define o build estático sem dependências.
3. Adicione `OFFICE_URL` com a origem HTTPS real recebida do Render, por exemplo no formato `https://SEU-SERVICO.onrender.com` (substitua pelo valor do painel). Não inclua senha, parâmetros ou caminho. Essa URL é pública por natureza.
4. Faça o deploy. O build falha se a URL estiver ausente ou inválida, evitando link de produção inventado.
5. Abra a página e confira os dois links: escritório e `/#terminal`. O login acontece só no domínio Render, sem iframe ou proxy da sessão pela Vercel.

Se o domínio Render mudar, atualize `OFFICE_URL` e redeploye a Vercel. Não coloque a senha de acesso em variáveis da Vercel: ela não precisa conhecê-la.

## 3. Validação após publicação

- [ ] Build Docker e serviço Render ativos, health check aprovado.
- [ ] URL pública Render exige login; senha incorreta é recusada.
- [ ] Após login, escritório abre no desktop e no celular.
- [ ] Terminal mostra fonte Gamma/CLOB; falhas externas são exibidas sem dados inventados.
- [ ] Operações de teste usam somente carteira paper.
- [ ] Agentes sem sessão de pessoa não acessam a carteira.
- [ ] Vercel apresenta aviso de demonstração e links para a origem correta.
- [ ] Nenhum plano pago/disco foi contratado.

## Validação local do preparo

```sh
python3 -m unittest -v tests/test_render_bootstrap.py
node --check deploy/vercel/build.mjs
# Defina OFFICE_URL com a URL real antes do build:
node deploy/vercel/build.mjs
```

O preparo dos arquivos e os testes locais **não significam que uma conta cloud foi conectada nem que os dois deploys estão publicados**. Confirme os painéis e as URLs reais antes de anunciar disponibilidade. Não foi executado build Docker local se Docker não estiver instalado no ambiente.
