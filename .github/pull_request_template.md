## Descrição
<!-- Resumo breve do que esta PR faz -->

## Tipo de Mudança
- [ ] Correção de bug
- [ ] Nova feature
- [ ] Refatoração
- [ ] Documentação
- [ ] Testes
- [ ] Infra/CI

## Issue Relacionada
Closes #<!-- número da issue -->

## Checklist
- [ ] Código compila sem erros (`python -m py_compile ...`)
- [ ] Testes existentes passam (`pytest tests/ -v`)
- [ ] Novos testes adicionados (se aplicável)
- [ ] Documentação atualizada (README, docstrings)
- [ ] Variáveis de ambiente documentadas no .env.example
- [ ] Sem breaking changes não intencionais

## Como Testar
```bash
# 1. Instalar dependências
pip install -r requirements.txt

# 2. Configurar ambiente
cp .env.example .env

# 3. Subir postos HTTP (issue #8) ou usar mock
# python -m src.api.services.posto_http ...

# 4. Iniciar API
uvicorn src.api.main:app --reload --port 8000

# 5. Testar endpoints
curl http://localhost:8000/health
curl -X POST http://localhost:8000/api/consultas/combinar \
  -H "Content-Type: application/json" \
  -d '{"combustivel": "gasolina_comum", "cidade": "Belém", "estrategia": "concorrente"}'

# 6. Verificar docs interativas
# http://localhost:8000/docs
```