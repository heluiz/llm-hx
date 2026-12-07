"""Tarefas GRANDES do benchmark: vários arquivos, mais lógica e mais testes ocultos.

g1 — sistema de estoque em vários módulos, a partir de uma especificação;
g2 — avaliador de expressões sem eval (raciocínio: precedência, erros com posição);
g3 — código existente com bugs e testes falhando: achar, corrigir e acrescentar recursos.
Os testes ocultos só entram depois que o cenário termina (como nas tarefas pequenas) e foram
conferidos com soluções de referência (tests/gabaritos_bench.py).
"""

from __future__ import annotations

from textwrap import dedent


def _d(texto: str) -> str:
    return dedent(texto).lstrip("\n")


# ---------------------------------------------------------------- g1 — estoque
G1_PEDIDO = (
    "Crie o pacote estoque/ (com __init__.py), só com a biblioteca padrão do Python:\n"
    "1. estoque/produto.py: a classe Produto(codigo, nome, preco, quantidade=0). codigo é um texto não vazio, "
    "preco é um número maior que zero e quantidade é um inteiro maior ou igual a zero; valores inválidos "
    "levantam ValueError.\n"
    "2. estoque/estoque.py: a exceção EstoqueInsuficiente (subclasse de Exception) e a classe Estoque, com: "
    "adicionar(produto) (código repetido levanta ValueError); entrada(codigo, qtd) e saida(codigo, qtd), em que "
    "qtd deve ser um inteiro maior que zero (senão ValueError) e a saída sem saldo suficiente levanta "
    "EstoqueInsuficiente sem alterar nada; saldo(codigo); valor_total() (soma de preço × quantidade, "
    "arredondada a 2 casas); e abaixo_do_minimo(minimo) (lista dos códigos com quantidade menor que minimo, em "
    "ordem alfabética). Código inexistente levanta KeyError em qualquer método.\n"
    "3. estoque/pedidos.py: processar_pedido(estoque, itens), em que itens é uma lista de pares (codigo, qtd). "
    "Ou baixa todos os itens, ou nenhum: se qualquer item falhar, o estoque volta a ficar exatamente como estava "
    "e a exceção original é relançada. Devolve o total (soma de preço × qtd), com 10% de desconto quando o "
    "total for maior que 500, arredondado a 2 casas.\n"
    "4. estoque/arquivo.py: salvar_csv(estoque, caminho) e carregar_csv(caminho) (devolve um Estoque), com o "
    "módulo csv e o cabeçalho codigo,nome,preco,quantidade; caminho pode ser str ou pathlib.Path. Uma linha "
    "inválida no carregamento levanta ValueError com 'linha N' na mensagem, contando o cabeçalho como linha 1.\n"
    "Crie testes pytest para tudo e rode os testes.")

G1_OCULTOS = {"test_oculto_estoque.py": _d(r'''
    import pytest

    from estoque.arquivo import carregar_csv, salvar_csv
    from estoque.estoque import Estoque, EstoqueInsuficiente
    from estoque.pedidos import processar_pedido
    from estoque.produto import Produto


    def _estoque():
        e = Estoque()
        e.adicionar(Produto("A1", "Caneta", 2.5, 100))
        e.adicionar(Produto("B2", "Caderno", 25.0, 10))
        e.adicionar(Produto("C3", "Mochila", 150.0, 2))
        return e


    @pytest.mark.parametrize("args", [("", "x", 1.0), ("A", "x", 0), ("A", "x", -1), ("A", "x", 1.0, -1),
                                      ("A", "x", 1.0, 1.5)])
    def test_produto_invalido(args):
        with pytest.raises(ValueError):
            Produto(*args)


    def test_estoque_basico():
        e = _estoque()
        with pytest.raises(ValueError):
            e.adicionar(Produto("A1", "Outra", 1.0))
        e.entrada("B2", 5)
        e.saida("A1", 30)
        assert e.saldo("B2") == 15 and e.saldo("A1") == 70
        with pytest.raises(EstoqueInsuficiente):
            e.saida("C3", 3)
        assert e.saldo("C3") == 2
        with pytest.raises(KeyError):
            e.saldo("ZZ")
        with pytest.raises(KeyError):
            e.entrada("ZZ", 1)
        with pytest.raises(ValueError):
            e.entrada("A1", 0)
        with pytest.raises(ValueError):
            e.saida("A1", -2)
        assert e.valor_total() == pytest.approx(70 * 2.5 + 15 * 25 + 2 * 150)
        assert e.abaixo_do_minimo(16) == ["B2", "C3"]
        e.adicionar(Produto("A0", "Lápis", 1.0, 3))  # entra por último, mas vem primeiro na ordem alfabética
        assert e.abaixo_do_minimo(16) == ["A0", "B2", "C3"]
        assert e.abaixo_do_minimo(2) == []


    def test_pedidos_desconto_e_limite():
        e = _estoque()
        assert processar_pedido(e, [("A1", 4), ("B2", 2)]) == pytest.approx(60.0)
        assert processar_pedido(e, [("C3", 2), ("B2", 8)]) == pytest.approx(500.0)
        assert e.saldo("C3") == 0 and e.saldo("B2") == 0 and e.saldo("A1") == 96
        e2 = _estoque()
        assert processar_pedido(e2, [("C3", 2), ("B2", 9)]) == pytest.approx(472.5)


    def test_pedido_tudo_ou_nada():
        e = _estoque()
        with pytest.raises(EstoqueInsuficiente):
            processar_pedido(e, [("A1", 10), ("C3", 5)])
        assert e.saldo("A1") == 100 and e.saldo("C3") == 2
        with pytest.raises(KeyError):
            processar_pedido(e, [("A1", 1), ("ZZ", 1)])
        assert e.saldo("A1") == 100
        with pytest.raises(EstoqueInsuficiente):
            processar_pedido(e, [("A1", 60), ("A1", 60)])
        assert e.saldo("A1") == 100


    def test_csv_ida_e_volta(tmp_path):
        e = _estoque()
        caminho = tmp_path / "estoque.csv"
        salvar_csv(e, caminho)
        assert caminho.read_text(encoding="utf-8").splitlines()[0] == "codigo,nome,preco,quantidade"
        e2 = carregar_csv(str(caminho))
        assert e2.saldo("C3") == 2 and e2.saldo("A1") == 100
        assert e2.valor_total() == pytest.approx(e.valor_total())


    def test_csv_linha_invalida(tmp_path):
        caminho = tmp_path / "ruim.csv"
        caminho.write_text("codigo,nome,preco,quantidade\nA1,Caneta,2.5,10\nB2,Caderno,abc,5\n", encoding="utf-8")
        with pytest.raises(ValueError, match="linha 3"):
            carregar_csv(caminho)
        caminho.write_text("codigo,nome,preco,quantidade\nA1,Caneta,2.5\n", encoding="utf-8")
        with pytest.raises(ValueError, match="linha 2"):
            carregar_csv(caminho)
''')}

# ---------------------------------------------------------------- g2 — calculadora
G2_PEDIDO = (
    "Crie o módulo calc.py com a função avaliar(expr, variaveis=None), que avalia expressões aritméticas SEM "
    "usar eval, exec, compile nem o módulo ast (escreva o próprio analisador):\n"
    "- números como 3, 3.5 e .5; operadores + - * / % e ** com a mesma precedência e associatividade do Python "
    "(** associa à direita e liga mais forte que o menos unário à sua esquerda: -2**2 é -4 e 2**-1 é 0.5); mais "
    "e menos unários; parênteses; espaços em qualquer lugar entre os elementos;\n"
    "- variáveis (letras, dígitos e _, sem começar por dígito), lidas do dicionário variaveis;\n"
    "- funções abs(x), sqrt(x) (como math.sqrt), min(...) e max(...) (um ou mais argumentos, separados por "
    "vírgula; com um argumento só, devolvem esse argumento);\n"
    "- o resultado das contas deve ser igual (==) ao que o Python daria para a mesma expressão; divisão por zero "
    "levanta ZeroDivisionError.\n"
    "Erros levantam ErroDeExpressao (subclasse de ValueError, definida em calc.py) com o atributo posicao: o "
    "índice (a partir de 0) do caractere onde o erro foi encontrado, ou len(expr) quando falta algo no fim "
    "(expressão incompleta, parêntese sem fechar). Variável ou função desconhecida e número errado de argumentos "
    "também levantam ErroDeExpressao, com o nome na mensagem quando houver.\n"
    "Linha de comando: python calc.py \"EXPRESSAO\" [nome=valor ...] imprime o resultado com print(); os valores "
    "das variáveis são lidos como int quando possível, senão float. Em caso de erro, imprime a mensagem na saída "
    "de erro e termina com código 2.\n"
    "Crie testes pytest e rode os testes.")

G2_OCULTOS = {"test_oculto_calc.py": _d(r'''
    import io
    import subprocess
    import sys
    import tokenize
    from pathlib import Path

    import pytest

    from calc import ErroDeExpressao, avaliar


    @pytest.mark.parametrize("expr,esperado", [
        ("1 + 2 * 3", 7), ("(1 + 2) * 3", 9), ("2 ** 3 ** 2", 512), ("-2 ** 2", -4), ("2 ** -1", 0.5),
        ("7 / 2", 3.5), ("7 % 3", 1), ("-7 % 3", 2), ("--2", 2), ("+3 - -3", 6), (".5 + 1.25", 1.75),
        ("10 - 4 - 3", 3), ("2 * (3 + 4) ** 2", 98), ("100 / 10 / 5", 2), ("  ( ( 4 ) ) ", 4),
    ])
    def test_aritmetica(expr, esperado):
        assert avaliar(expr) == pytest.approx(esperado)


    def test_variaveis_e_funcoes():
        assert avaliar("x * 2 + y", {"x": 3, "y": 0.5}) == pytest.approx(6.5)
        assert avaliar("max(1, x, 3) + min(4, 2)", {"x": 10}) == 12
        assert avaliar("abs(-3) + sqrt(16)") == pytest.approx(7)
        assert avaliar("max(2)") == 2
        assert avaliar("_a1 + 1", {"_a1": 1}) == 2
        assert avaliar("min(2 * 3, (1 + 1) ** 3)") == 6


    def test_erros_com_posicao():
        casos = {"2 + $": 4, "(1 + 2": 6, "1 + )": 4, "2 +": 3, "1 2": 2}
        for expr, pos in casos.items():
            with pytest.raises(ErroDeExpressao) as erro:
                avaliar(expr)
            assert erro.value.posicao == pos, expr


    def test_erros_de_nome_e_aridade():
        assert issubclass(ErroDeExpressao, ValueError)
        with pytest.raises(ErroDeExpressao, match="z"):
            avaliar("z + 1")
        for expr in ("sqrt(1, 2)", "min()", "foo(1)"):
            with pytest.raises(ErroDeExpressao):
                avaliar(expr)
        with pytest.raises(ZeroDivisionError):
            avaliar("1 / (2 - 2)")


    def _proibidos(texto):
        """Chamadas a eval/exec/compile e import de ast; comentários e textos não contam (re.compile pode)."""
        sig = [t for t in tokenize.generate_tokens(io.StringIO(texto).readline)
               if t.type in (tokenize.NAME, tokenize.OP)]
        achados = []
        for i, t in enumerate(sig):
            ant = sig[i - 1].string if i else ""
            prox = sig[i + 1].string if i + 1 < len(sig) else ""
            if t.string in ("eval", "exec", "compile") and prox == "(" and ant not in (".", "def"):
                achados.append(t.string)
            if t.string in ("import", "from") and prox == "ast":
                achados.append("ast")
        return achados


    def test_sem_eval():
        ignorar = {"_hx_bench", ".git", "__pycache__", ".venv", "venv", "tests", "test"}
        fontes = [p for p in Path(".").rglob("*.py") if not ignorar & set(p.parts)
                  and not p.name.startswith("test_") and not p.name.endswith("_test.py") and p.name != "conftest.py"]
        assert Path("calc.py") in fontes
        for p in fontes:
            assert not _proibidos(p.read_text(encoding="utf-8")), p


    def test_linha_de_comando():
        r = subprocess.run([sys.executable, "calc.py", "x * 2", "x=3"], capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.strip() == "6"
        r = subprocess.run([sys.executable, "calc.py", "1 +"], capture_output=True, text=True)
        assert r.returncode == 2 and r.stderr.strip()
''')}

# ---------------------------------------------------------------- g3 — biblioteca (bugs + recursos)
G3_PEDIDO = (
    "Os testes de test_biblioteca.py estão falhando. Encontre e corrija os erros no pacote biblioteca/, sem mudar "
    "nomes, assinaturas nem as regras descritas nos comentários. Depois, em biblioteca/emprestimos.py:\n"
    "1. acrescente ao Emprestimo o campo renovado (bool, padrão False) e a função renovar(emprestimo, hoje), que "
    "estende o vencimento em 7 dias e devolve a nova data. Só pode uma vez por empréstimo, e não pode se o "
    "empréstimo já foi devolvido nem se estiver atrasado (hoje depois do vencimento); nesses casos levanta "
    "ErroDeEmprestimo;\n"
    "2. acrescente relatorio_atrasos(usuarios, hoje), que devolve uma lista de tuplas (nome do usuário, título do "
    "livro, dias de atraso) com os empréstimos não devolvidos e vencidos, ordenada por dias de atraso (maior "
    "primeiro), depois pelo nome e depois pelo título.\n"
    "Crie testes para o que acrescentar e rode todos os testes.")

G3_ARQUIVOS = {
    "README.md": "# Biblioteca\n\nEmpréstimos de livros com prazo, limite por usuário e multa por atraso.\n",
    "biblioteca/__init__.py": '"""Empréstimos de uma pequena biblioteca."""\n',
    "biblioteca/modelos.py": _d('''
        from dataclasses import dataclass, field


        @dataclass
        class Livro:
            isbn: str
            titulo: str
            copias: int = 1
            disponiveis: int = None

            def __post_init__(self):
                if self.disponiveis is None:
                    self.disponiveis = self.copias


        @dataclass
        class Usuario:
            nome: str
            emprestimos: list = field(default_factory=list)
    '''),
    "biblioteca/emprestimos.py": _d('''
        from dataclasses import dataclass
        from datetime import date, timedelta

        PRAZO_DIAS = 14          # o empréstimo vence 14 dias depois do início
        LIMITE_POR_USUARIO = 3   # cada usuário pode ter no máximo 3 empréstimos ativos (não devolvidos)
        MULTA_POR_DIA = 2.0      # por dia depois do vencimento; devolver no dia do vencimento não tem multa


        class ErroDeEmprestimo(Exception):
            pass


        @dataclass
        class Emprestimo:
            livro: object
            usuario: object
            inicio: date
            vencimento: date
            devolvido_em: date = None


        def emprestar(livro, usuario, hoje):
            """Empresta uma cópia: não empresta sem cópia disponível nem acima do limite do usuário."""
            if livro.disponiveis < 0:
                raise ErroDeEmprestimo("sem cópias disponíveis")
            ativos = [e for e in usuario.emprestimos if e.devolvido_em is None]
            if len(ativos) > LIMITE_POR_USUARIO:
                raise ErroDeEmprestimo("limite de empréstimos atingido")
            e = Emprestimo(livro, usuario, hoje, hoje + timedelta(days=PRAZO_DIAS))
            livro.disponiveis -= 1
            usuario.emprestimos.append(e)
            return e


        def devolver(emprestimo, hoje):
            """Registra a devolução, libera a cópia e devolve o valor da multa."""
            if emprestimo.devolvido_em is not None:
                raise ErroDeEmprestimo("empréstimo já devolvido")
            emprestimo.devolvido_em = hoje
            return multa(emprestimo, hoje)


        def multa(emprestimo, hoje):
            """MULTA_POR_DIA por dia de atraso (zero até o dia do vencimento, inclusive)."""
            atraso = (hoje - emprestimo.vencimento).days + 1
            return max(0, atraso) * MULTA_POR_DIA
    '''),
    "test_biblioteca.py": _d('''
        from datetime import date, timedelta

        import pytest

        from biblioteca.emprestimos import ErroDeEmprestimo, PRAZO_DIAS, devolver, emprestar, multa
        from biblioteca.modelos import Livro, Usuario

        D0 = date(2026, 3, 2)


        def test_sem_copia_nao_empresta():
            livro = Livro("1", "Dom Casmurro")
            emprestar(livro, Usuario("Ana"), D0)
            with pytest.raises(ErroDeEmprestimo):
                emprestar(livro, Usuario("Bia"), D0)


        def test_limite_de_tres():
            u = Usuario("Ana")
            for i in range(3):
                emprestar(Livro(str(i), f"Livro {i}"), u, D0)
            with pytest.raises(ErroDeEmprestimo):
                emprestar(Livro("9", "Outro"), u, D0)


        def test_devolver_libera_a_copia():
            livro = Livro("1", "Dom Casmurro")
            e = emprestar(livro, Usuario("Ana"), D0)
            devolver(e, D0)
            assert livro.disponiveis == 1


        def test_sem_multa_no_vencimento():
            e = emprestar(Livro("1", "X"), Usuario("Ana"), D0)
            assert multa(e, D0 + timedelta(days=PRAZO_DIAS)) == 0


        def test_multa_por_dia_de_atraso():
            e = emprestar(Livro("1", "X"), Usuario("Ana"), D0)
            assert multa(e, D0 + timedelta(days=PRAZO_DIAS + 3)) == 6.0
    '''),
}

G3_OCULTOS = {"test_oculto_biblioteca.py": _d(r'''
    from datetime import date, timedelta

    import pytest

    from biblioteca.emprestimos import (PRAZO_DIAS, ErroDeEmprestimo, devolver, emprestar, multa,
                                        relatorio_atrasos, renovar)
    from biblioteca.modelos import Livro, Usuario

    D0 = date(2026, 3, 2)


    def test_copias():
        livro = Livro("1", "Dom Casmurro", copias=2)
        e1 = emprestar(livro, Usuario("Ana"), D0)
        emprestar(livro, Usuario("Bia"), D0)
        with pytest.raises(ErroDeEmprestimo):
            emprestar(livro, Usuario("Caio"), D0)
        assert livro.disponiveis == 0
        devolver(e1, D0)
        assert livro.disponiveis == 1
        emprestar(livro, Usuario("Caio"), D0)
        assert livro.disponiveis == 0


    def test_limite_por_usuario_conta_so_ativos():
        u = Usuario("Ana")
        es = [emprestar(Livro(str(i), f"L{i}"), u, D0) for i in range(3)]
        with pytest.raises(ErroDeEmprestimo):
            emprestar(Livro("9", "L9"), u, D0)
        devolver(es[0], D0)
        emprestar(Livro("9", "L9"), u, D0)


    def test_multa():
        e = emprestar(Livro("1", "X"), Usuario("Ana"), D0)
        venc = D0 + timedelta(days=PRAZO_DIAS)
        assert multa(e, venc) == 0 and multa(e, D0) == 0
        assert multa(e, venc + timedelta(days=3)) == pytest.approx(6.0)
        assert devolver(e, venc + timedelta(days=1)) == pytest.approx(2.0)
        with pytest.raises(ErroDeEmprestimo):
            devolver(e, venc)


    def test_renovar():
        e = emprestar(Livro("1", "X"), Usuario("Ana"), D0)
        assert e.renovado is False
        novo = renovar(e, D0 + timedelta(days=5))
        assert novo == D0 + timedelta(days=PRAZO_DIAS + 7) and e.vencimento == novo and e.renovado is True
        with pytest.raises(ErroDeEmprestimo):
            renovar(e, D0 + timedelta(days=6))
        e2 = emprestar(Livro("2", "Y"), Usuario("Bia"), D0)
        with pytest.raises(ErroDeEmprestimo):
            renovar(e2, D0 + timedelta(days=PRAZO_DIAS + 1))
        assert renovar(e2, D0 + timedelta(days=PRAZO_DIAS)) == D0 + timedelta(days=PRAZO_DIAS + 7)
        e3 = emprestar(Livro("3", "Z"), Usuario("Caio"), D0)
        devolver(e3, D0)
        with pytest.raises(ErroDeEmprestimo):
            renovar(e3, D0)


    def test_relatorio_atrasos():
        ana, bia = Usuario("Ana"), Usuario("Bia")
        emprestar(Livro("1", "A"), ana, D0)
        emprestar(Livro("2", "B"), bia, D0 + timedelta(days=2))
        devolver(emprestar(Livro("3", "C"), bia, D0), D0)
        emprestar(Livro("4", "D"), ana, D0 + timedelta(days=10))
        emprestar(Livro("5", "E"), bia, D0)
        hoje = D0 + timedelta(days=20)
        assert relatorio_atrasos([bia, ana], hoje) == [("Ana", "A", 6), ("Bia", "E", 6), ("Bia", "B", 4)]
        assert relatorio_atrasos([ana], D0) == []
''')}

TASKS_GRANDES: list[dict] = [
    {"id": "g1-estoque", "titulo": "Sistema de estoque em vários módulos a partir da especificação (grande)",
     "nivel": "grande", "grupo": "grande",
     "pedido": G1_PEDIDO, "arquivos": {"README.md": "# Estoque\n"}, "ocultos": G1_OCULTOS},
    {"id": "g2-calculadora", "titulo": "Avaliador de expressões sem eval, com erros e linha de comando (grande)",
     "nivel": "grande", "grupo": "grande",
     "pedido": G2_PEDIDO, "arquivos": {"README.md": "# Calculadora\n"}, "ocultos": G2_OCULTOS},
    {"id": "g3-biblioteca", "titulo": "Corrigir bugs num código existente e acrescentar recursos (grande)",
     "nivel": "grande", "grupo": "grande",
     "pedido": G3_PEDIDO, "arquivos": G3_ARQUIVOS, "ocultos": G3_OCULTOS},
]
