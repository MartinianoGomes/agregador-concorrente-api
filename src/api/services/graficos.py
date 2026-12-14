"""Gráficos SVG autocontidos para uso no JSON ou em relatórios locais."""
from html import escape


def barras(titulo, valores):
    maior = max([1, *valores.values()])
    h = 54 + 36 * len(valores)
    partes = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 500 {h}" role="img">',
        f'<title>{escape(titulo)}</title>',
        '<g font-family="Segoe UI, sans-serif" font-size="15" fill="#153637">',
        f'<text x="12" y="24" font-weight="bold">{escape(titulo)}</text>',
    ]
    for i, (rotulo, valor) in enumerate(valores.items()):
        y = 42 + 36*i
        largura = 255*valor/maior
        partes.extend([
            f'<text x="12" y="{y+15}">{escape(rotulo)}</text>',
            f'<rect x="130" y="{y}" width="{largura:.2f}" height="20" rx="5" fill="#008776"/>',
            f'<text x="398" y="{y+15}">{valor}</text>',
        ])
    return "".join(partes) + "</g></svg>"


def graficos(resultados, tempos):
    return {
        "precos": barras("Preço por litro (R$)", {r["posto"]: r["preco"] for r in resultados}),
        "estoque": barras("Saldo promocional (L)", {
            r["posto"]: r["litros_disponiveis"] for r in resultados
            if r.get("litros_disponiveis") is not None
        }),
        "tempos": barras("Tempo medido (ms)", tempos),
    }
