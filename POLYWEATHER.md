# Terminal PolyWeather dentro do escritório

## Abrir

No escritório da porta **8090**, clique em **Terminal**, na barra inferior. Também está no menu de ferramentas. A mesa abre numa janela sobre o escritório, não em um site externo. Fechar ou pressionar Escape devolve o foco ao escritório; reabrir preserva a página enquanto o escritório permanecer aberto.

A rota `/#terminal` abre diretamente essa janela. A opção **Abrir em aba** usa a mesma instalação, sessão e carteira, em `/polyweather/index.html`.

## Dados e fontes

- **PolyWeather:** observações, datas, estações, previsões e distribuições meteorológicas. Consulta de 60 s.
- **Gamma Polymarket:** busca pública de eventos de máxima diária por cidade e data; contratos, faixas, estado, preços de catálogo e identificadores dos dois outcomes. Cache de 30 s; tela atualiza o catálogo em até 60 s.
- **CLOB Polymarket:** livro público do token selecionado, melhor bid/ask e profundidade. Consulta visual a cada 15 s, cache de 10 s. O título e a faixa no ticker deixam claro qual contrato está cotado.
- Datas e unidades meteorológicas não são convertidas nem silenciosamente associadas a outro dia. Mudar a data da boleta seleciona o evento daquele dia; a previsão meteorológica mantém a própria data.
- A busca tenta o slug exato e depois a busca pública Gamma (até 2 páginas de 20 resultados por tipo, cache 120 s). A cidade é conferida pelo slug ou título e a data pelo slug diário; candidatos ambíguos não são associados. A lista informa quando é parcial. O seletor apresenta as datas encontradas. O campo **Outra cidade** permite procurar cidades fora da API de clima, explicitamente rotuladas **somente mercado Gamma**, sem observação/previsão/distribuição fabricadas. Cidades adicionais ficam nesta sessão da tela. Nem todas as cidades da API de clima terão mercado na Polymarket.
- YES e NO são identificados pelos nomes dos outcomes, não pela ordem presumida. Para mercados `v2`, usa `positionIds`; para `v1` ou legado sem versão, `clobTokenIds`. Versões desconhecidas são rejeitadas.

APIs consultadas: `https://gamma-api.polymarket.com/events?slug=...` , `https://gamma-api.polymarket.com/public-search?q=...`, `https://gamma-api.polymarket.com/markets/{id}` e `https://clob.polymarket.com/book?token_id=...`. Somente leitura pública, sem chaves, assinaturas ou ordens. Os hosts são fixos e redirecionamentos não são seguidos.

Documentação oficial consultada:
- https://docs.polymarket.com/market-data/overview
- https://docs.polymarket.com/market-data/prices-order-books
- https://docs.polymarket.com/market-data/market-details
- https://docs.polymarket.com/trading/fees

## Cotações reais, carteira paper

A carteira começa com US$ 10.000 virtuais e nenhuma posição. A carteira criada na entrega anterior foi copiada com SQLite backup, sem reiniciar o saldo ou sobrescrever uma carteira existente do escritório. O processo separado da porta 8092 foi parado; o estado ativo passou para `VO_STATUS_DIR/polyweather/paper.sqlite`.

Na boleta, **Polymarket · CLOB (automático)**:
1. Selecione cidade e data; confira o evento.
2. Escolha uma faixa na tabela Gamma ou no seletor de contrato.
3. Escolha YES/NO e a quantidade.
4. A entrada estimada usa o **VWAP das asks para a quantidade inteira**, não o midpoint da Gamma. O servidor consulta novamente o livro ao confirmar. Se o preço exceder o confirmado, rejeita a simulação.
5. Confirme o modo paper e registre a compra virtual.
6. A marcação automática usa o **melhor bid** do token; o loop de marcação roda a cada 15 s. O valor é indicativo para toda a posição, não garantia de liquidação nessa quantidade.
7. **Encerrar** estima VWAP das bids para a posição inteira. O servidor exige profundidade e preço mínimo confirmado. Não há encerramento parcial.

O spread afeta o P&L imediatamente. Nas operações automáticas, o servidor consulta o detalhe atual Gamma e aplica **a regra oficial publicada**, não o seletor de taxa manual. `feesEnabled=false` explícito permite taxa zero; quando habilitada, exige `feeSchedule` válido e curva suportada (`exponent=1`). Usa `C × rate × p × (1 − p)` por nível de preço, com arredondamento de 5 casas e evidência persistida na entrada/saída. Não presume taxa zero quando os parâmetros faltam. A taxa do simulador é estimativa pela regra oficial, não cobrança executada na bolsa: sem rebates, gás, maker orders ou reconstrução dos fills por contraparte. O servidor rejeita débito superior ou recebimento líquido inferior ao confirmado na boleta.

## Resultado oficial e liquidação paper

A cada aproximadamente 60 s, enquanto o servidor estiver ativo, verifica posições com token no detalhe Gamma. Também verifica após reinício e ao pedir atualização. **Fechado** ou preços próximos de 0/1 sozinhos nunca bastam. Exige estado explícito resolvido, fechado, sem aceitar ordens, vetor binário exato 0/1 e conferência de market/condition/token/outcome. Em `v2`, exige `resolutionStatus=resolved`; divergência UMA, disputa, proposta e payout ambíguo mantêm a posição aberta com motivo.

A liquidação paga virtualmente `quantidade × payout`, realiza o P&L líquido do custo da entrada, grava evidência Gamma/identidade/data e fecha a posição na mesma transação SQLite do crédito e histórico. Repetição, concorrência ou reinício não creditam duas vezes. Não envia transação, não resgata on-chain e não simula gás. Posições manuais não são resolvidas por adivinhação. Uma indisponibilidade Gamma não apaga saldo nem presume resultado.

A aba **Liquidações** apresenta os últimos 100 registros, valor creditado, P&L, fonte e evidência no título da célula; o JSON exportado inclui esses registros. O estado de verificação aparece em cada posição e no rodapé. Isso reproduz o resultado informado pela Gamma de maneira conservadora, não verificação independente on-chain.

A alternativa **Manual · cenário independente** preserva a versão anterior: preços digitados e marcação manual. Posições legadas não são convertidas em tokens por adivinhação. A origem da marcação aparece em cada posição.

## Falhas e bloqueios

- Não usa probabilidade meteorológica como preço.
- Não preenche dados faltantes com zero ou cotação inventada.
- Livro com erro, sem timestamp válido, com mais de 90 s ou mais de 30 s à frente do servidor não pode preencher uma operação simulada.
- Falha da Gamma preserva catálogo anterior como stale e bloqueia nova compra ao livro.
- Falha do CLOB ou ausência de bid preserva o último valor da posição com alerta de cotação atrasada, sem transformá-lo em preço atual.
- Book/token e condition ID são conferidos. Tokens arbitrários não podem ser consultados pelo proxy: precisam ter vindo do catálogo ou de posição persistida.
- Liquidação automática somente paper e com evidência final explícita. Contrato fechado sem confirmação, disputado, reembolso/void ou vetor não binário fica pendente; não inventa US$ 0/1.
- Não há Hummingbot, wallet real, alavancagem, venda a descoberto, agentes operando ou chamadas de IA.

## Acesso e execução

Segue a autenticação, allowlist de host e proteção de origem já existentes no escritório. As rotas `/api/polyweather/*` exigem acesso de pessoa; o token de agentes não acessa a carteira nem a altera. O iframe é local e de mesma origem, sem `localhost` no código do navegador ou porta adicional.

A carteira é única por instância/`VO_STATUS_DIR`, compartilhada por pessoas autorizadas desse escritório; não é um sistema de contas financeiras multiusuário.

Não foi alterada a licença, o jogo, o estúdio comercial ou os limites de agentes. Fonte incluída no pacote AGPL do escritório.

## Testes

```sh
python3 -m unittest -v tests/test_community_polyweather.py tests/test_polyweather_gamma_lifecycle.py
python3 tests/test_community_polyweather_browser.py
```

O navegador exige Playwright/Chromium apenas para teste. O runtime novo usa somente a biblioteca padrão do Python e os recursos web já disponíveis. Os testes utilizam estado temporário, dados de mercado fictícios identificados como fixtures e nenhum envio de ordens ou inferência paga. O smoke com Gamma/CLOB reais foi somente leitura, sem criar posições na carteira entregue.

O pacote público não inclui `vo-data`, SQLite da prévia, chaves, histórico privado ou dependências instaladas. Faça backup do banco com o servidor parado, ou via SQLite backup; a exportação JSON é relatório de resumo, posições abertas e até 1.000 eventos recentes, não restauração automática.
