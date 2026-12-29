# Hands-on | Criando um agente ReAct com Amazon Bedrock, AWS Lambda e AWS Step Functions

[English](README.md) · **OrderPilot** · AIP-C01 · Skill 2.1.2 · 60–90 min

Para responder “Quanto tempo costuma levar uma entrega?”, um assistente pode consultar a política de frete da loja. Agora, se você perguntar “Quando chega **o meu pedido**?”, ele precisa descobrir o que aconteceu com aquela compra.

É aí que entra o **ReAct**, um padrão que combina raciocínio e ação. O modelo propõe o próximo passo, a aplicação executa uma ferramenta autorizada e devolve o resultado. Com essa informação, o modelo decide se já pode responder ou se precisa fazer outra consulta. Um pagamento pendente, por exemplo, pode explicar por que o pedido ainda não saiu da loja.

## Conhecendo o OrderPilot

O OrderPilot é um assistente de atendimento de uma loja fictícia. Você vai assumir o papel de atendente e informar o número do pedido e a dúvida do cliente no Step Functions. A própria tela de execução serve de interface. Nela, você acompanha o caminho percorrido até a resposta, sem precisar instalar um aplicativo.

Imagine que o cliente só queira confirmar o pagamento. E se, na mesma mensagem, ele também perguntar quando a compra vai chegar? Guarde seu palpite sobre quais consultas serão necessárias. Vamos conferir nas duas primeiras execuções.

## Arquitetura e permissões

![Quem pode consultar um pedido?](architecture/1-pt.png)

**1.** O Step Functions chama a função Lambda de planejamento. **2.** Ela envia a pergunta e a descrição das ferramentas ao Nova Lite pela API Converse do Bedrock. **3.** O fluxo encaminha a solicitação validada a uma das três funções Lambda de consulta. **4.** A função escolhida lê um campo do DynamoDB e devolve o resultado ao fluxo.

A função de planejamento pode chamar o modelo e não tem acesso ao banco. As três ferramentas compartilham permissão de leitura na tabela. É o código que escolhe o campo retornado. Em produção, antes de iniciar o fluxo, confira se a pessoa tem autorização para consultar aquele pedido.

[Versão simplificada em Mermaid](architecture/mermaid.md)

## Pré-requisitos

- [ ] Entre em uma conta de testes da AWS em **US East (N. Virginia), us-east-1**. Mantenha essa região até o final.

- [ ] Confira o acesso ao Nova Lite v1, ao CloudShell e aos serviços abaixo, inclusive as permissões para criar e remover papéis e políticas do IAM e passar papéis aos serviços.

- [ ] Use dados fictícios e nomes disponíveis. O histórico pode guardar entradas e saídas. Se já existir algum dos recursos abaixo, pare antes de criar os demais.

Há cobrança por uso. A estimativa para seis execuções curtas é inferior a US$ 1 com preços sob demanda. Confira os preços do [Bedrock](https://aws.amazon.com/bedrock/pricing/) e do [Step Functions](https://aws.amazon.com/step-functions/pricing/) antes de repetir os testes em escala.

## Conhecendo a estrutura do projeto

Comece pelo [planner.py](code/planner.py). O prompt de sistema orienta o Nova Lite sobre quando buscar mais dados. O código confere o número do pedido sugerido e recusa várias chamadas simultâneas. Depois, abra o [tools.py](code/tools.py). O mesmo código atende às três consultas e usa a última palavra do nome da função para escolher o campo. Por isso, mantenha os nomes indicados.

```text
📂 orderpilot/
├── 📂 code/
│   ├── 📄 access.py + planner-policy.json + tools-policy.json → IAM
│   ├── 📄 planner.py → planner.zip → Bedrock Converse
│   └── 📄 tools.py → tools.zip → DynamoDB GetItem
├── 📂 inputs/
│   ├── 📄 item-1001.json … item-1003.json → DynamoDB
│   └── 📄 run-1.json … run-6.json → Step Functions
└── 📄 workflow.json → Amazon States Language
```

[Baixe o orderpilot.zip](https://raw.githubusercontent.com/higorbarbosa/hands-on-bedrock-react-orderpilot/main/orderpilot.zip). Guarde o arquivo original para o CloudShell e extraia uma cópia no computador. Deixe os dois ZIPs internos fechados para enviar ao Lambda. Você não precisa instalar Git ou AWS CLI nem usar CloudFormation.

## ☁️ O que você vai criar

| Recurso AWS | Nome | Para que serve |
|---|---|---|
| Tabela DynamoDB | OrderPilotOrders | Guarda os três pedidos fictícios. |
| Papéis IAM | orderpilot-planner-role, orderpilot-tools-role | Separam o acesso ao modelo da leitura da tabela. |
| Função Lambda | orderpilot-planner | Chama a API Converse uma vez a cada passagem por Plan. |
| Funções Lambda | orderpilot-get-order, orderpilot-get-payment, orderpilot-get-shipping | Consultam produto, pagamento ou entrega. |
| Máquina de estados Standard do Step Functions | OrderPilot212 | Coordena as chamadas, decisões e tentativas. |
| IAM | StepFunctions-OrderPilot212-role-… | Papel e políticas gerados para o fluxo invocar as funções. |
| Grupos do CloudWatch Logs | /aws/lambda/orderpilot-… | Guardam os logs de cada função testada. |

## Passo a passo

### 1. Faça a pergunta ao Nova Lite sem ferramentas

Abra **Amazon Bedrock → Workbench**. Selecione **Amazon Nova Lite v1** e **On-demand**. Você vai usar um modelo já disponível, sem criar um endpoint. O objetivo é ver o que ele consegue responder sozinho.

![Seleção do Nova Lite](images/infra-console-01.png)

Abra uma conversa nova e cole a pergunta em inglês para facilitar a comparação com os prints.

Order #1001. What is my payment status and when will my package arrive?

![Pergunta antes de conectar as ferramentas](images/infra-console-02.png)

Clique em **Run**. Procure uma confirmação de pagamento e uma data de entrega. No teste, o modelo sugeriu consultar a loja. Mesmo que sugerisse uma data, ainda não teríamos como verificá-la.

![Resposta sem acesso aos pedidos](images/infra-console-03.png)

### 2. Cadastre três pedidos na loja

Abra **DynamoDB → Tables → Create table**. Use `OrderPilotOrders`, chave de partição `orderId` do tipo **String**, sem chave de classificação e com capacidade sob demanda. Como texto, 001 e 1 são identificadores diferentes. Clique em **Create table**.

![Tabela e chave de partição](images/infra-create-04.png)

Aguarde **Active**, selecione a tabela e clique em **Explore table items**.

![Tabela ativa](images/infra-console-05.png)

Clique em **Create item → JSON view**. Mantenha **DynamoDB JSON** ativado. O marcador S indica texto. Mais adiante, nos testes, usaremos JSON simples.

![Editor de itens](images/infra-create-06.png)

Substitua todo o conteúdo pelo [item-1001](inputs/item-1001.json) e clique em **Create item**. Esse pedido já foi pago e está em trânsito.

![Pedido pago em trânsito](images/infra-create-07.png)

Repita com o [item-1002](inputs/item-1002.json). Repare no pagamento pendente. O cliente precisa entender por que o produto ainda não saiu da loja.

![Pagamento pendente](images/infra-create-08.png)

Salve o [item-1003](inputs/item-1003.json) separadamente. Como a entrega já ocorreu, conseguiremos distinguir uma falha na consulta de um dado ausente.

![Pedido entregue](images/infra-create-09.png)

Execute **Scan** em Explore items. Confira os três números e a grafia dos campos antes de continuar.

![Os três pedidos cadastrados](images/infra-console-10.png)

### 3. Prepare as permissões do Lambda no CloudShell

Abra o CloudShell na barra do console. Em **Actions → Upload file**, envie o arquivo externo `orderpilot.zip`. Vamos usar um único script de configuração para evitar que você precise digitar duas políticas de confiança à mão.

![Envio no CloudShell](images/infra-console-11.png)

Leia o [access.py](code/access.py) antes de executar. O script permite que o Lambda assuma os papéis, associa AWSLambdaBasicExecutionRole para os logs e inclui uma política chamada LabAccess em cada papel. Compare as permissões de [planejamento](code/planner-policy.json) e [consulta](code/tools-policy.json). Execute uma vez a partir da pasta inicial.

```bash
mkdir op212 && cd op212 && unzip -q "$HOME/orderpilot.zip" && ls && ls code
python3 code/access.py
```

![Dois papéis com permissões diferentes](images/infra-console-12.png)

### 4. Crie as quatro funções Lambda

Em **Lambda → Event Functions → Create function**, escolha **Author from scratch**. Comece com `orderpilot-get-order`, Python 3.13 e x86_64.

![Primeira função de consulta](images/infra-create-13.png)

Expanda **Additional settings**. Em Execution role, marque **Use an existing role** e selecione `orderpilot-tools-role`. A opção padrão cria outro papel sem a permissão de leitura que acabamos de configurar.

![Papel de execução existente](images/infra-create-14.png)

Confira o nome e clique em **Create Event Function**. Mantenha as opções padrão de rede.

![Resumo da criação da função](images/infra-create-15.png)

Abra **Code → Update** e escolha a opção de envio de arquivo ZIP.

![Menu de atualização](images/infra-create-16.png)

Clique em **Upload**, selecione `code/tools.zip` na pasta extraída e salve. O arquivo lambda_function.py fica na raiz desse ZIP.

![Envio do pacote da ferramenta](images/infra-create-17.png)

Em **Runtime settings → Edit**, confirme **Python 3.13** e `lambda_function.lambda_handler`. Se aparecer “Cannot find module 'index'”, veja se o ambiente ficou em Node.js.

![Ambiente Python e handler](images/infra-create-18.png)

Repita os passos para `orderpilot-get-payment` e `orderpilot-get-shipping` com o mesmo papel e tools.zip. Ao criar `orderpilot-planner`, troque **os dois** por `orderpilot-planner-role` e `code/planner.zip`. Em **Configuration → General configuration → Edit**, ajuste o timeout do planejador para **20 segundos** para dar tempo à inferência.

![Tempo limite do planejador](images/infra-create-19.png)

Em **Configuration → Permissions**, confira se o planejador tem `bedrock:InvokeModel`. Essa permissão autoriza a chamada Converse do planner.py.

![Acesso do planejador ao Bedrock](images/infra-console-20.png)

Abra uma das ferramentas e procure `dynamodb:GetItem`. Se aparecer acesso ao modelo, corrija o papel de execução antes de testar.

![Leitura do DynamoDB pela ferramenta](images/infra-console-21.png)

### 5. Teste cada função separadamente

Na orderpilot-get-order, abra **Test**. Crie um evento de teste sem salvar, com apenas `{"orderId":"1001"}`, e execute.

![Evento de teste do pedido 1001](images/infra-console-22.png)

Expanda **Details**. Procure **Headphones**. Essa função só precisa devolver o produto e o identificador.

![Resposta com o produto](images/infra-verify-23.png)

Teste orderpilot-get-payment com `{"orderId":"1002"}`. A captura mostra os logs. Role até **Response** e confira **PENDING**. O aviso verde sozinho não confirma o valor.

![Logs da consulta de pagamento](images/infra-verify-24.png)

Na orderpilot-get-shipping, volte ao pedido 1001. Compare a previsão de 12 de janeiro com a tabela.

![Previsão de entrega](images/infra-verify-25.png)

Na orderpilot-planner, cole [run-1.json](inputs/run-1.json). Procure `action` e `toolUse` na saída expandida. No teste, o modelo pediu get_payment. O planejador para nesse ponto porque cabe ao fluxo executar a ferramenta.

![Primeira resposta do planejador](images/infra-verify-26.png)

### 6. Conecte as etapas

Abra **Step Functions → Get started**. Se você já usou o serviço, entre em **State machines → Create state machine**.

![Início do Step Functions](images/infra-console-27.png)

Escolha **Create your own** para começar com um fluxo vazio.

![Fluxo em branco](images/infra-create-28.png)

Dê o nome `OrderPilot212`. Selecione **Standard** para consultar o histórico de execução e examinar cada etapa.

![Fluxo Standard](images/infra-create-29.png)

Troque a linguagem de consulta de **JSONata** para **JSONPath**. O fluxo usa campos próprios dessa sintaxe, como ResultPath e Variable nas condições.

![Seleção da linguagem de consulta](images/infra-create-30.png)

Abra [workflow.json](workflow.json) em um editor de texto. Substitua as quatro ocorrências de `ACCOUNT_ID` pelos 12 dígitos da sua conta sem hífens. Cole a definição inteira em **Code**. Confira se os quatro ARNs apontam para suas funções. Guarde a cópia editada em local privado.

![Definição do fluxo e condições de parada](images/infra-create-31.png)

Em **Config**, selecione **Create new role**. O Step Functions precisa de um papel próprio para chamar as quatro funções.

![Papel de execução do fluxo](images/infra-create-32.png)

Clique em **Create**. Confira as permissões propostas, principalmente a lista de funções Lambda, antes de confirmar.

![Políticas geradas](images/infra-create-33.png)

Abra o link do papel e anote o nome dele e das políticas gerenciadas pelo cliente criadas junto com ele. Vamos precisar desses nomes na limpeza. Volte para **OrderPilot212**.

![Máquina de estados pronta](images/infra-verify-34.png)

### 7. Compare uma consulta com duas

Clique em **Start execution**. Use um nome diferente a cada teste, substitua a entrada pelo [run-1](inputs/run-1.json) e confirme. Em **Output**, compare `answer` com `trace`. No teste final de pagamento, o fluxo chamou get_payment uma vez e passou duas vezes por Plan, primeiro para escolher a ferramenta e depois para responder.

![Apenas pagamento, op-payment-v2](images/infra-verify-35.png)

Agora inicie outra execução com [run-2](inputs/run-2.json). É a pergunta do Workbench. Antes de ler a resposta, acompanhe o caminho destacado.

![Pergunta combinada no Step Functions](images/infra-verify-36.png)

Abra a saída da execução. A resposta confirmou o pagamento e informou a previsão de entrega para 12 de janeiro.

![Resposta para o pedido 1001](images/infra-verify-37.png)

Examine as etapas. Contamos três passagens por Plan. O trace registra os resultados que voltaram ao planejador. Assim você pode conferir de onde vieram os dados da resposta.

![Evidências das duas consultas](images/infra-verify-38.png)

![Como o fluxo chegou à resposta combinada](architecture/2-pt.png)

**1.** Plan propõe uma ação. **2.** Route seleciona Payment. **3.** PAID volta por Observe até Plan. **4.** A próxima escolha leva a Shipping. **5.** O resultado volta para uma última chamada ao modelo. **6.** Route encaminha finish para Answer. A sequência pode variar mesmo com temperatura zero.

### 8. E se o pedido ainda não saiu da loja?

Execute [run-3](inputs/run-3.json) para o pedido 1002. Bastou uma consulta para identificar o pagamento pendente. Veja se o assistente evita prometer uma data.

![Pagamento pendente](images/infra-verify-39.png)

Use [run-4](inputs/run-4.json) para consultar o produto do pedido 9999. A ferramenta devolveu ORDER_NOT_FOUND e o assistente pediu o número correto. Repetir a consulta com o mesmo número não resolveria.

![Pedido inexistente](images/infra-verify-40.png)

### 9. Simule uma falha temporária

Execute [run-5](inputs/run-5.json). Com `simulateFailure` em true, qualquer ferramenta escolhida devolve TEMPORARILY_UNAVAILABLE antes de ler o DynamoDB. O Bedrock continua disponível. Mesmo com uma pergunta sobre entrega, o modelo começou pelo pagamento.

![Falha simulada na ferramenta](images/infra-verify-41.png)

Conte as passagens por Payment e Plan no histórico. Foram três tentativas de Payment e uma única passagem por Plan. O fluxo já sabe qual ação repetir.

![Duas esperas entre três tentativas](images/infra-verify-42.png)

Confira `retries.count` e `outcome.status`. **Succeeded** indica que o fluxo terminou conforme a regra definida. **LIMIT_REACHED** informa à aplicação que ainda não há uma resposta sobre a entrega.

![Parada controlada após três falhas](images/infra-verify-43.png)

![Novas tentativas sem repetir a inferência](architecture/3-pt.png)

**1.** Plan escolhe Payment. **2.** Check tool detecta o erro. **3.** Count failures soma uma falha. **4.** Abaixo de três, o fluxo espera um segundo e volta à mesma ferramenta. **5.** Na terceira falha, ele para. Há outra proteção em Observe. Se o modelo pedir uma terceira rodada de consultas, o fluxo para antes de devolver esse último resultado a Plan.

Execute [run-6](inputs/run-6.json) com o mesmo pedido e a mesma pergunta, agora sem a simulação. O modelo consultou o pagamento e depois a entrega.

![Execução sem falha simulada](images/infra-verify-44.png)

Confira **Delivered January 6** na tabela. Como só retiramos a simulação, sabemos que o registro já estava lá.

![Entrega confirmada](images/infra-verify-45.png)

O histórico inclui dois testes extras. Em op-payment, o modelo consultou também a entrega. Refinamos o prompt de sistema e repetimos o teste em op-payment-v2. Em op-delivered, variamos a pergunta. Para comparar seus resultados, use as seis entradas acima.

![Histórico com as execuções exploratórias](images/infra-verify-46.png)

## Se algo sair diferente

- **REVIEW** — Abra a última Task e procure `fault`. Confira região, papel e tempo limite. O planejador também encaminha para Review pedidos de ferramentas inesperadas ou com número divergente. O lab sinaliza a revisão sem enviar notificações.

- **ValidationException** — Confira se orderId é String no DynamoDB. Use JSON tipado do DynamoDB apenas no cadastro e JSON simples nas execuções.

## Limpeza dos recursos

Espere as execuções terminarem. Em **Step Functions → State machines**, selecione OrderPilot212, clique em **Actions → Delete** e confirme o nome.

![Exclusão da máquina de estados](images/infra-cleanup-47.png)

No **Lambda**, filtre por `orderpilot-`. Selecione somente o planejador e as três funções que você criou.

![Quatro funções selecionadas](images/infra-cleanup-48.png)

Clique em **Actions → Delete**. Confira novamente os quatro nomes e confirme. Os grupos de logs têm ciclo de vida próprio.

![Confirmação da exclusão](images/infra-cleanup-49.png)

Em **DynamoDB → Tables**, exclua OrderPilotOrders. Para esses dados fictícios, deixe desmarcada a opção de criar um backup.

![Exclusão da tabela de teste](images/infra-cleanup-50.png)
1. Em **CloudWatch → Log groups**, apague os quatro grupos formados por /aws/lambda/ e o nome de cada função.
2. Em **IAM → Roles**, exclua os dois papéis orderpilot e o papel do Step Functions anotado antes. As políticas embutidas são excluídas junto com eles. Preserve as políticas gerenciadas pela AWS.
3. Em **IAM → Policies**, apague apenas as políticas criadas para esse fluxo após conferir que não têm associações. As nossas começavam por LambdaInvokeScopedAccessPolicy e XRayAccessPolicy. Compare os sufixos completos com suas anotações.
4. No CloudShell, confira a pasta do lab e remova apenas os arquivos que você adicionou. Se criou a pasta vazia conforme o guia, execute `cd "$HOME" && rm -ri op212 orderpilot.zip` e confira cada confirmação.

Atualize as seis listas acima. Usamos o CloudShell para a contagem final. Cada zero indica que não sobrou nenhum recurso do lab naquela categoria.

![Conferência final dos recursos](images/infra-cleanup-51.png)

## Dica para o exame

Quando a questão mencionar uso de ferramentas, procure quem autoriza e executa a operação. Aqui o Nova Lite sugere a ferramenta, o planejador valida o pedido e o Step Functions chama a função Lambda. Uma falha temporária na ferramenta pode ser tratada sem repetir a inferência.

## Resumo e conclusão

A pergunta sobre o pedido 1001 foi a mesma no Workbench e na execução combinada. O que mudou foi a informação disponível para o assistente. Agora você consegue localizar na tabela o dado que sustenta cada parte da resposta.

O pedido 1003 mostrou outra decisão de projeto. O modelo escolhe qual informação precisa consultar e o fluxo define até onde insistir. Se a consulta falhar, o atendente sabe que ainda precisa verificar a entrega antes de informar qualquer data ao cliente.

[Bedrock tool use](https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use-inference-call.html) · [Step Functions & Lambda](https://docs.aws.amazon.com/step-functions/latest/dg/connect-lambda.html)
