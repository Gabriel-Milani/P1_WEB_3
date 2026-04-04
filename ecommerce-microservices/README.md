# E-commerce com Microsservicos

Desenvolvido com Python, FastAPI, SQLite, HTML e CSS.

O sistema foi dividido em cinco servicos independentes, cada um com responsabilidade propria, comunicacao via API REST e persistencia isolada.

## Descricao dos servicos

- `product-service`: responsavel pelo cadastro e consulta de produtos.
- `user-service`: responsavel pelo cadastro e consulta de usuarios.
- `inventory-service`: responsavel pelo controle de estoque por produto.
- `payment-service`: responsavel pelo processamento e validacao de pagamentos.
- `order-service`: responsavel pela criacao e orquestracao de pedidos.

## Portas utilizadas

- `frontend`: `8010`
- `product-service`: `8001`
- `user-service`: `8002`
- `order-service`: `8003`
- `inventory-service`: `8004`
- `payment-service`: `8005`

## Pre-requisitos

- Python 3 instalado
- `pip` disponivel no terminal
- Postman ou Insomnia (opcional, para testar a colecao)

## Estrutura do projeto

```text
ecommerce-microservices/
  README.md
  requirements.txt
  frontend/
    main.py
    requirements.txt
    templates/
    static/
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

Execute na raiz do projeto:

```bash
cd ecommerce-microservices
python -m pip install -r requirements.txt
```

## Formas de execucao

### Opcao 1: iniciar pela interface web

Essa opcao inicia o frontend e sobe automaticamente todos os microsservicos.

```bash
cd frontend
python main.py
```

Abra no navegador:

```text
http://127.0.0.1:8010
```

### Opcao 2: iniciar apenas o frontend

```bash
cd frontend
python main.py --frontend-only
```

### Opcao 3: iniciar cada servico manualmente

Abra um terminal para cada servico e execute os comandos abaixo dentro da pasta correspondente.

#### Product Service

```bash
uvicorn main:app --reload --port 8001
```

#### User Service

```bash
uvicorn main:app --reload --port 8002
```

#### Inventory Service

```bash
uvicorn main:app --reload --port 8004
```

#### Payment Service

```bash
uvicorn main:app --reload --port 8005
```

#### Order Service

```bash
uvicorn main:app --reload --port 8003
```

## Funcionalidades disponiveis

- cadastro de produto
- criacao de usuario
- atualizacao de estoque
- criacao de pedido
- processamento de pagamento
- consulta do status final do pedido
- fluxo completo de compra pela interface web

## Colecao de requisicoes

O projeto possui uma colecao em:

[`postman/ecommerce_microservices_collection.json`](C:/P1_WEB_3/ecommerce-microservices/postman/ecommerce_microservices_collection.json)

Essa colecao contem, no minimo:

- criacao de produto
- criacao de usuario
- criacao de pedido
- processamento de pagamento
- consulta de status do pedido
- fluxo completo com sucesso
- fluxo de falha por estoque insuficiente

## Como importar a colecao no Postman

1. Abra o Postman.
2. Clique em `Import`.
3. Selecione o arquivo `postman/ecommerce_microservices_collection.json`.
4. Execute as requisicoes conforme a sequencia desejada.

## Evidencia obrigatoria de funcionamento

### Fluxo completo com sucesso

1. Inicie os servicos.
2. Abra a pasta `Fluxo Completo` na colecao.
3. Execute:
4. `Cadastrar Produto`
5. `Cadastrar Usuario`
6. `Configurar Estoque Suficiente`
7. `Consultar Estoque`
8. `Criar Pedido`
9. `Consultar Pedido Final`

Resultado esperado:

- pedido final com status `PAGO`
- estoque atualizado apos a compra
- confirmacao final do pedido disponivel para consulta

### Fluxo de falha controlada

1. Inicie os servicos.
2. Abra a pasta `Fluxo Completo` na colecao.
3. Execute:
4. `Configurar Estoque Insuficiente`
5. `Tentar Criar Pedido Sem Estoque`

Resultado esperado:

- retorno HTTP `400`
- mensagem de erro indicando `Estoque insuficiente`

## Requisitos tecnicos atendidos

- comunicacao entre servicos via API REST
- separacao de responsabilidades entre os servicos
- persistencia isolada por servico
- ausencia de acesso direto ao banco de dados de outro servico

## Observacoes finais

- Cada servico possui seu proprio banco SQLite.
- Os arquivos `.db` sao criados automaticamente na pasta de cada servico.
- Toda integracao entre servicos ocorre por chamadas HTTP.
