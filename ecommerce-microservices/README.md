# E-commerce com Microsservicos

Projeto academico simples para demonstrar arquitetura de microsservicos aplicada a um e-commerce usando Python, FastAPI, SQLite e comunicacao via HTTP REST.

O sistema possui cinco servicos independentes, cada um com sua propria persistencia isolada em SQLite:

- `product-service`: cadastro e consulta de produtos
- `user-service`: cadastro e consulta de usuarios
- `inventory-service`: controle de estoque por produto
- `payment-service`: simulacao de pagamento
- `order-service`: orquestracao da criacao de pedidos

## Portas utilizadas

- Product Service: `8001`
- User Service: `8002`
- Order Service: `8003`
- Inventory Service: `8004`
- Payment Service: `8005`

## Pre-requisitos

- Python 3 instalado
- `pip` disponivel no terminal
- Postman (opcional, para importar a colecao)

## Estrutura do projeto

```text
ecommerce-microservices/
  README.md
  product-service/
    main.py
    requirements.txt
  user-service/
    main.py
    requirements.txt
  inventory-service/
    main.py
    requirements.txt
  payment-service/
    main.py
    requirements.txt
  order-service/
    main.py
    requirements.txt
  postman/
    ecommerce_microservices_collection.json
```

## Instalacao das dependencias

Abra um terminal para cada servico e execute os comandos abaixo.

### Product Service

```bash
cd product-service
pip install -r requirements.txt
```

### User Service

```bash
cd user-service
pip install -r requirements.txt
```

### Inventory Service

```bash
cd inventory-service
pip install -r requirements.txt
```

### Payment Service

```bash
cd payment-service
pip install -r requirements.txt
```

### Order Service

```bash
cd order-service
pip install -r requirements.txt
```

## Ordem recomendada de inicializacao

Inicie os servicos nesta ordem:

1. `product-service`
2. `user-service`
3. `inventory-service`
4. `payment-service`
5. `order-service`

## Comandos para rodar cada servico

Execute cada comando em um terminal separado, dentro da pasta correspondente.

### Product Service

```bash
uvicorn main:app --reload --port 8001
```

### User Service

```bash
uvicorn main:app --reload --port 8002
```

### Inventory Service

```bash
uvicorn main:app --reload --port 8004
```

### Payment Service

```bash
uvicorn main:app --reload --port 8005
```

### Order Service

```bash
uvicorn main:app --reload --port 8003
```

## Como importar a colecao do Postman

1. Abra o Postman
2. Clique em `Import`
3. Selecione o arquivo `postman/ecommerce_microservices_collection.json`
4. Execute as requisicoes na ordem sugerida nas pastas da colecao

## Como reproduzir o cenario de sucesso

1. Inicie os cinco servicos
2. Na colecao Postman, abra a pasta `Fluxo Completo`
3. Execute as requisicoes do grupo `Cenario 1 - Sucesso` nesta ordem:
   - `Cadastrar Produto`
   - `Cadastrar Usuario`
   - `Configurar Estoque Suficiente`
   - `Consultar Estoque`
   - `Criar Pedido`
   - `Consultar Pedido Final`
4. Resultado esperado:
   - pedido criado com status `PAGO`
   - estoque reduzido apos o pagamento

## Como reproduzir o cenario de falha

1. Inicie os cinco servicos
2. Na colecao Postman, abra a pasta `Fluxo Completo`
3. Execute as requisicoes do grupo `Cenario 2 - Falha Controlada` nesta ordem:
   - `Configurar Estoque Insuficiente`
   - `Tentar Criar Pedido Sem Estoque`
4. Resultado esperado:
   - retorno HTTP `400`
   - mensagem informando `Estoque insuficiente`

## Observacoes importantes

- Cada servico possui seu proprio arquivo SQLite
- Cada servico possui armazenamento isolado
- Os arquivos `.db` sao criados automaticamente na pasta de cada servico
- Nenhum servico acessa diretamente os dados de outro
- Toda integracao entre servicos acontece via HTTP REST
