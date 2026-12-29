# LiteWallet v1.0 — Requisitos

IDs fixos por issue e atividade. Em divergência, prevalecem as issues vinculadas (28/12/2026). Páginas de `LiteWallet-issues-e-subissues-2026-12-27.pdf`. “A definir” sinaliza decisão aberta.

- Geral — Isolar dados e objetos por tenant. Testar com dois tenants, incluindo IDs, vínculos e filtros cruzados.
- Geral — Omitir dados pessoais e financeiros, mídias, credenciais e URLs temporárias de logs e evidências. Simular Google, IA e e-mail nos testes automatizados.
- Geral — Somar só despesas registradas, uma vez por compra. Itens e reentregas não aumentam o total.

## [#3 — Identidade e Tenant](https://github.com/campos-labs/litewallet/issues/3) · pp. 8–14

- **3.1 Base.** Em clone limpo, seguir README, iniciar FastAPI e migrar PostgreSQL vazio até `head`. Testar inicialização e conexão assíncrona. CI isolada em PRs e pushes na `main` verifica qualidade, dependências, migrações e testes com cobertura. Permissões mínimas, Actions por SHA completo e check obrigatório após validação.
- **3.2 Identidade.** O primeiro acesso válido cria usuário, identidade e tenant individual na mesma transação. A chave é (provedor, `sub`). Acessos concorrentes não duplicam registros. Mudar o e-mail preserva o tenant. E-mails iguais não unificam identidades.
- **3.3 Login.** Sem senha local. Somente Google via OpenID Connect. Validar a resposta e seu vínculo com a tentativa antes de criar conta ou sessão. Cancelamento, resposta inválida, expirada ou desvinculada não criam nenhuma das duas.
- **3.4 Sessão.** Recusar o JWT ao completar 15 min. Novo login recupera o mesmo tenant. Renovar apenas em sessão ativa. Encerrar aos 30 min de inatividade ou 4 h desde o login, o que vier primeiro. Renovação isolada não conta como atividade, não reinicia prazos nem reabre sessão. Testar os três limites com relógio controlado.
- **3.5 Isolamento.** Derivar o tenant da identidade autenticada e aplicar o contexto por transação. Usar RLS nas tabelas por tenant. Separar o papel da API do migrador. Recusar contexto ausente ou inválido. Conexões reutilizadas não herdam contexto.
- **3.6 Prova.** Testar leitura, inserção, atualização e exclusão sob os papéis reais da API e, quando disponível, do worker. Distinguir bloqueio por RLS de falta de permissão. Estender aos objetos privados e à expiração das autorizações em 4.3.

## [#4 — Recebimento de mídias](https://github.com/campos-labs/litewallet/issues/4) · pp. 15–21

- **4.1 Armazenamento.** Antecipar a escolha de 6.6. O cliente envia imagem ou áudio diretamente ao armazenamento privado. Conhecer a chave não concede acesso. Verificar existência, gravação, leitura autorizada e exclusão.
- **4.2 Estado.** `GET /media/{media_id}` retorna metadados e estado do `MediaAsset` do titular, sem credenciais ou autorização de envio. Distinguir envio pendente, confirmação, rejeição e expiração.
- **4.3 Autorização.** `POST /media/upload-url` cria a mídia vinculada ao tenant e retorna `media_id` e instruções temporárias de escrita para um único objeto. Negar leitura, listagem, outra chave ou uso após expiração. A definir — validade.
- **4.4 Validação.** Na confirmação, verificar titularidade, existência, conteúdo real, formato, integridade, tamanho e duração aplicável. Objeto ausente, alheio ou inválido não cria execução nem intenção de publicação. Mídia alheia não revela a execução. Tratar abandono conforme 4.6. A definir — formatos e limites por modalidade.
- **4.5 Confirmação.** Somente `POST /media/{media_id}/complete` inicia o processamento. Após o commit de 5.2, devolver `202 Accepted`, `workflow_id` e rota de acompanhamento. Repetições concorrentes ou posteriores devolvem o mesmo ID.
- **4.6 Retenção.** Documentar eventos de exclusão, limpeza de abandonos e exemplos de dados permitidos, omitidos ou mascarados nos logs. Comprovar a exclusão sem afetar outras mídias. A definir — prazos de retenção e exclusão.

## [#5 — Processamento assíncrono](https://github.com/campos-labs/litewallet/issues/5) · pp. 22–29

- **5.1 Fila.** Configurar RabbitMQ, roteamento e Celery por ambiente. No Compose, o worker consome a fila prevista e reinicia independentemente da API. A indisponibilidade da fila é detectável.
- **5.2 Atomicidade.** Uma transação PostgreSQL confirma a mídia, cria uma `WorkflowExecution` e uma intenção de publicação por tenant e mídia. Falha parcial reverte tudo e permite nova tentativa.
- **5.3 Publicação.** Retomar intenções ao iniciar e periodicamente, com espera progressiva e o mesmo `workflow_id`. Monitorar pendências e falhas. Exigir confirmação positiva do broker e roteamento correto. Sem confirmação ou sem rota, manter a intenção pendente.
- **5.4 Consumo.** Conferir execução, tenant e mídia antes de ler o objeto. Testar RLS e reuso da conexão com o papel real do worker. Controlar reentregas simultâneas por `workflow_id`. O reconhecimento do consumo é distinto da confirmação de publicação.
- **5.5 Falhas.** Registrar tentativas e motivos. Retomar falhas transitórias no mesmo workflow. Esgotadas as tentativas, a falha fica identificável. Mídia sem despesa conclui sem nova tentativa. A definir — limites, intervalos e condições do worker, separados da publicação.
- **5.6 Consulta.** `GET /workflows/{workflow_id}` distingue espera, processamento, conclusão com ou sem despesa, revisão pendente e falha técnica. Só referenciar despesa existente. Consultar não dispara processamento.
- **5.7 Recuperação.** Simular queda após commit, reinício, broker indisponível, confirmação perdida, ausência de rota e reentrega. Recuperar sem nova chamada do cliente nem duplicar despesas ou pendências.

## [#6 — Interpretação assistida por IA](https://github.com/campos-labs/litewallet/issues/6) · pp. 30–36

- **6.1 Contrato.** Validar com Pydantic valor, data, estabelecimento, categoria sugerida e itens. Indicar campos ausentes, ilegíveis ou ambíguos. Distinguir candidata parcial, mídia sem despesa, saída inválida e falha do provedor.
- **6.2 Agente.** Executar `create_agent` do LangChain no worker somente com mídia autorizada. Rejeitar saída incompatível com 6.1 antes de 7.2. A aplicação controla tenant, classificação final e gravação. A definir — dados enviados e retenção pelo provedor.
- **6.3 Imagem.** Preservar o total informado no comprovante e os itens legíveis separadamente, inclusive em imagens parciais. Não inventar itens ou valores.
- **6.4 Áudio.** Preservar o valor falado no mesmo contrato da imagem. Testar relatos completos, incompletos, ambíguos e sem despesa.
- **6.5 Qualidade.** Comparar amostras autorizadas com resultados esperados por campo e modalidade. Registrar acertos, ausências, divergências, configuração e limitações. Sinalizar incertezas. Valor ausente não vira zero. A definir — métricas e limiares.
- **6.6 Escolhas.** Selecionar armazenamento antes de 4.1 e modelo com imagem, áudio e saída estruturada. Validar do upload à consulta da execução e da eventual despesa. Configurar por ambiente, independentemente da hospedagem. A definir — fornecedores e modelo inicial.

## [#7 — Registro financeiro](https://github.com/campos-labs/litewallet/issues/7) · pp. 37–43

- **7.1 Categoria.** A aplicação classifica mesmo sem IA. Aceitar apenas categorias permitidas pelo catálogo. Sugestão ausente ou desconhecida segue regra documentada, sem criar categoria arbitrária. A definir — catálogo e regra para categoria ausente.
- **7.2 Decisão.** Registrar automaticamente a candidata válida sem ambiguidade. Informar o motivo de pendência ou conclusão sem lançamento. Nunca presumir valor nem pedir sua revisão. Falha técnica segue 5.5. A definir — campos mínimos, moeda, data ausente, destino de valor não confiável e itens parciais.
- **7.3 Gravação.** Persistir despesa, itens e vínculo com a execução em uma transação, com precisão monetária e integridade por tenant. Falha em um item reverte tudo. Reentrega do mesmo workflow preserva o resultado.
- **7.4 Duplicidade.** Comparar mídias distintas do mesmo tenant por valor, data e estabelecimento. Uma possível repetição fica pendente, fora dos totais. O titular pode manter duas compras legítimas semelhantes. A definir — critérios de comparação.
- **7.5 Resolução.** O titular consulta o motivo, confirma, rejeita ou corrige campos permitidos, exceto o valor. Revalidar e atualizar o workflow. Decisões concorrentes produzem um único resultado final coerente. A definir — campos editáveis.
- **7.6 Histórico.** Vincular execução, candidata, decisões e eventual despesa. Registrar origem, autor, momento, motivo e resultado. Operações revertidas não aparecem como concluídas.

## [#8 — Consultas e relatórios](https://github.com/campos-labs/litewallet/issues/8) · pp. 44–53

- **8.1 Consulta.** `GET /expenses` combina período, categoria e estabelecimento. Sem resultados, retorna coleção vazia. `GET /expenses/{expense_id}` detalha a compra e seus itens.
- **8.2 Resumo.** `GET /reports/summary` usa os filtros de 8.1. Python e PostgreSQL calculam os indicadores. Uma compra de R$ 80 com itens de R$ 30 e R$ 50 soma R$ 80. A definir — fuso, cortes e precisão.
- **8.3 CSV.** Exportar o mesmo recorte e totais da consulta. Testar conjunto vazio, acentos, separadores, aspas e quebras de linha. A definir — formato e acesso.
- **8.4 Análise.** IA opcional explica os indicadores sem alterar números, categorias ou período. Desativada, não recebe chamadas. Falha ou saída inconsistente preserva o relatório básico. A definir — dados mínimos.
- **8.5 HTML.** Gerar período, indicadores, detalhes e explicação opcional. Tratar períodos vazios e exibir marcação de entrada como texto. Gerar não envia e-mail.
- **8.6 Destinatário.** Enviar sob demanda somente ao endereço confirmado pelo titular. O login Google não confirma o destino. Mudar o endereço exige nova confirmação.
- **8.7 Agenda.** Permitir alterar ou desativar envios semanais e mensais. Validar preferência e destino antes do envio. Para o mesmo período, os totais coincidem com os do envio sob demanda. Testar viradas de semana, mês e ano sem omitir períodos ou duplicar ciclos.
- **8.8 Recuperação.** Separar estados de geração e envio. Falha de geração impede envio. Após falha de entrega, reutilizar o relatório original, período, tenant e destinatário ainda autorizado. Não reenviar entrega confirmada. Registrar tentativas e falhas persistentes. A definir — limites de reenvio e tratamento de entrega incerta.
- **8.9 Aceite integrado.** Testar com dois tenants o fluxo de login, upload de imagem e áudio, consulta de execução, mídia sem despesa e resolução de pendência. Rejeitar a segunda foto do mesmo recibo de R$ 80. Consulta, resumo, CSV e e-mail devem manter R$ 80 após reconfirmação, reentrega e recuperação do envio. Registrar ambiente, comandos, resultado e limitações.

**Fora da v1.0** — portal, vídeo, PDF, Telegram, WhatsApp, Google Sheets, importação e conciliação de extratos CSV/OFX.
