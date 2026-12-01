# Monitor Bookings GRU

Monitor de disponibilidade do agendamento público de selagem de celulares e similares, com alertas via Telegram.

## Como a execução automática é disparada
O agendamento periódico é feito externamente pelo cron-job.org, que chama a API oficial do GitHub para iniciar o workflow "Monitorar Bookings GRU - Automático" a cada 10 minutos.

O workflow do GitHub usa somente workflow_dispatch. Isso evita depender do evento schedule nativo do GitHub, que não estava criando execuções neste repositório. Os três monitores são executados em jobs independentes e paralelos; uma etapa final consolida os históricos do Booking e do BB RI. O Chromium do Playwright é guardado em cache compartilhado entre os jobs para reduzir downloads repetidos; a instalação tem limite de quatro minutos por job.

## Configuração do monitor
Em Settings > Secrets and variables > Actions, mantenha estes dois secrets:
- TELEGRAM_BOT_TOKEN
- TELEGRAM_CHAT_ID

No Telegram, abra o bot e envie /start.

## Disparo externo (cron-job.org)
- Método: POST
- URL: https://api.github.com/repos/KindleIntel/minitor-booking-gru/actions/workflows/monitor-agendado.yml/dispatches
- Headers:
  - Accept: application/vnd.github+json
  - Authorization: Bearer <FINE_GRAINED_GITHUB_TOKEN>
  - X-GitHub-Api-Version: 2022-11-28
  - Content-Type: application/json
- Body: {"ref":"main","inputs":{"origem":"cron-job.org"}}
- Agendamento: a cada 10 minutos, fuso America/Sao_Paulo.

O token deve ser Fine-grained, limitado somente a este repositório, com a permissão Actions: Read and write. Nunca incluir o token em arquivos públicos ou logs.

## Funcionamento
O monitor verifica o mês apresentado inicialmente e o mês seguinte, procura dias selecionáveis e, para cada dia, tenta identificar horários disponíveis. O estado é salvo em state.json para evitar alertas repetidos; combinações de data/horário que desaparecem e voltam poderão gerar novo alerta.

A automação apenas notifica; não realiza reservas.


## Monitor de preços NVIDIA RTX 5070 Ti

O mesmo disparo do cron-job.org inicia o job independente `price_monitor.py`, em paralelo aos monitores de Booking e BB RI, a cada 10 minutos.

- Produto monitorado: NVIDIA GeForce RTX 5070 Ti (16 GB).
- Limite: alerta somente para preço anunciado **inferior a R$ 8.000,00**.
- Pagamento: considera o preço total anunciado, inclusive à vista/Pix; o alerta inclui o link para conferir a condição na loja.
- Condição: ignora anúncios que indiquem usado, seminovo, recondicionado ou Open Box.
- Fontes: PCFinder (comparador de ofertas) e páginas próprias de KaBuM!, TNT Info, Patoloco, Pichau e Terabyte.
- Outras lojas que podem aparecer no comparador: Amazon, Microgem, Guerra Digital, Setup Ninja, Login, Magalu, ITX Gamer, entre outras.
- Alertas: envia no Telegram quando uma oferta abaixo do limite aparece pela primeira vez ou quando o preço cai. Não repete o mesmo alerta a cada execução.
- O histórico compacto de preços/alertas fica no cache do GitHub Actions (o arquivo local `price_state.json` é ignorado pelo Git e não é versionado). O histórico é limitado a 500 registros e 30 dias.


### Fontes da pesquisa RTX 5070 Ti

Além do comparador PCFinder, o monitor abre páginas próprias de:
- KaBuM! — busca por RTX 5070 Ti;
- TNT Info — categoria de placas de vídeo;
- Patoloco — página inicial/ofertas;
- Pichau — categoria NVIDIA;
- TerabyteShop — busca por RTX 5070 Ti.

O script tenta extrair o preço anunciado em cada cartão de produto e prioriza o valor promocional indicado após "por:", ou o valor mais próximo de Pix/boleto/à vista. Cartões sem URL de produto, sem preço legível ou marcados como indisponíveis são descartados. Preços e estoque podem mudar entre as consultas.

A disponibilidade, o preço final, o vendedor, a condição do produto e o frete devem ser confirmados na página da loja antes da compra. Comparadores podem apresentar preço desatualizado ou link intermediário. A verificação atual filtra termos de produto usado/recondicionado, mas não consegue garantir automaticamente todos os detalhes de cada vendedor/marketplace.

## Monitor de Fatos Relevantes e Comunicados do Banco do Brasil

O mesmo disparo do cron-job.org inicia o job independente `ri_monitor.py`, em paralelo aos demais monitores, consultando a página oficial:
https://ri.bb.com.br/publicacoes-e-comunicados/fatos-relevantes-comunicados-e-avisos/

- Categorias: Fatos Relevantes e Comunicados ao Mercado.
- Frequência: a cada 10 minutos, no mesmo disparo externo dos demais monitores.
- Primeira execução: registra o acervo atualmente exibido como linha de base, sem enviar alertas retroativos.
- Execuções seguintes: compara os documentos pelo link, identifica publicações inéditas e envia título, categoria, data e link no Telegram.
- O histórico fica em `ri_state.json`; o job publica o arquivo como artefato e a etapa final de consolidação o versiona no repositório para evitar alertas duplicados entre execuções.
- Se a página não responder ou a estrutura mudar, o passo do monitor RI registra uma advertência/falha própria, sem interromper os monitores de Booking e RTX.

O monitor é somente informativo: não realiza operações nem toma decisões de investimento.

## Segurança
O repositório é público; código, arquivos e logs do projeto são visíveis para qualquer pessoa. Os valores dos secrets do GitHub Actions não são exibidos quando usados corretamente. O Fine-grained token usado pelo cron-job.org deve ser restrito a este repositório e apenas à permissão Actions: Read and write.
