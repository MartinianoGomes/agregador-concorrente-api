# Documentação · Abastece Norte

## Trabalho 2 · Serviços Web

- [Documentação técnica em PDF](documentacao.pdf) com arquitetura, modelagem, contrato REST, recuperação, requisitos e critérios de aceitação.
- [Contrato e diagramas](contrato-rest.md), [requisitos](requisitos.md) e [instruções de teste](reservas.md).
- [Relatório experimental](../resultados/trabalho2/relatorio.pdf) e [dados brutos](../resultados/trabalho2/medicoes.json).
- [Testes de carga, rede e reservas](../resultados/carga/relatorio.pdf), [resultados](../resultados/carga/resumo.json) e [guia de reprodução](carga.md).
- [Slides em HTML](apresentacao.html), [slides em PDF](apresentacao.pdf) e [roteiro da demonstração](roteiro.md). O HTML é autocontido e pode ser aberto localmente.
- Diagramas vetoriais de [casos de uso](casos-web.svg), [arquitetura](arquitetura-web.svg), [sequência](sequencia-web.svg) e [Circuit Breaker](circuito-web.svg).

## Trabalho 1 · Histórico TCP

Os diagramas anteriores foram preservados para comparação com a evolução Web.

- [Casos de uso](diagrama_casos_de_uso.png)
- [Arquitetura](diagrama_arquitetura.png)
- [Sequência](diagrama_sequencia.png)
- [Protocolo TCP](../PROTOCOLO.md)

## Atualização dos materiais

Na raiz da API, execute `python -m scripts.materiais` para recriar o documento e os slides HTML. Os arquivos PDF entregues são cópias da versão revisada. Para atualizá-los, imprima os HTMLs pelo navegador usando o tamanho CSS da página, sem cabeçalhos ou rodapés. Confira os números citados nos slides se substituir os resultados dos experimentos.
