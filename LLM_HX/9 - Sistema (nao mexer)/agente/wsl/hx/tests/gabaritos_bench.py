"""Soluções de referência das tarefas do benchmark (só para conferir os testes ocultos).

test_bench_tarefas.py roda os testes ocultos de cada tarefa duas vezes: nos arquivos iniciais (tem
que falhar) e com a solução daqui por cima (tem que passar, junto com os testes visíveis). Assim um
teste oculto errado aparece aqui, e não como "falhou" injusto num cenário do benchmark.
"""

from textwrap import dedent


def _d(texto: str) -> str:
    return dedent(texto).lstrip("\n")


T1 = {"texto.py": _d('''
    import re
    import unicodedata


    def slugify(s):
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").lower()
        return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


    def contar_palavras(s):
        contagem = {}
        for palavra in re.findall(r"\\w+", s.lower()):
            contagem[palavra] = contagem.get(palavra, 0) + 1
        return contagem
''')}

T2 = {"carrinho.py": _d('''
    """Carrinho de compras simples."""


    class Carrinho:
        def __init__(self):
            self.itens = []  # (nome, preco_unitario, quantidade)

        def adicionar(self, nome, preco, quantidade=1):
            if quantidade <= 0:
                raise ValueError("quantidade deve ser positiva")
            self.itens.append((nome, preco, quantidade))

        def subtotal(self):
            return sum(preco * qtd for _, preco, qtd in self.itens)

        def total(self, cupom=None):
            sub = self.subtotal()
            if cupom == "DESC10":
                sub = sub * 0.9
            frete = 0 if sub > 200 else 15
            return round(sub + frete, 2)
''')}

T3 = {
    "tarefas.py": _d('''
        """Gerenciador de tarefas em linha de comando (dados em tarefas.json)."""
        import argparse
        import json
        import os
        import sys

        ARQUIVO = os.environ.get("TAREFAS_ARQUIVO", "tarefas.json")


        def carregar():
            if not os.path.exists(ARQUIVO):
                return []
            with open(ARQUIVO, encoding="utf-8") as f:
                return json.load(f)


        def salvar(tarefas):
            with open(ARQUIVO, "w", encoding="utf-8") as f:
                json.dump(tarefas, f, ensure_ascii=False, indent=2)


        def main(argv=None):
            p = argparse.ArgumentParser(prog="tarefas")
            p.add_argument("--adicionar", metavar="TEXTO")
            p.add_argument("--listar", action="store_true")
            p.add_argument("--pendentes", action="store_true")
            p.add_argument("--concluir", type=int, metavar="ID")
            a = p.parse_args(argv)
            tarefas = carregar()
            if a.adicionar:
                novo_id = max((t["id"] for t in tarefas), default=0) + 1
                tarefas.append({"id": novo_id, "texto": a.adicionar, "feita": False})
                salvar(tarefas)
                print(f"adicionada #{novo_id}")
            if a.concluir is not None:
                alvo = next((t for t in tarefas if t["id"] == a.concluir), None)
                if alvo is None:
                    print(f"tarefa #{a.concluir} não encontrada", file=sys.stderr)
                    return 1
                alvo["feita"] = True
                salvar(tarefas)
                print(f"concluida #{a.concluir}")
            if a.listar:
                for t in tarefas:
                    if a.pendentes and t["feita"]:
                        continue
                    print(f"[{'x' if t['feita'] else ' '}] #{t['id']} {t['texto']}")
            return 0


        if __name__ == "__main__":
            sys.exit(main())
    '''),
    "README.md": _d('''
        # tarefas

        Uso:

            python3 tarefas.py --adicionar "texto"
            python3 tarefas.py --listar
            python3 tarefas.py --listar --pendentes   # só as não feitas
            python3 tarefas.py --concluir ID          # marca como feita
    '''),
}

G1 = {
    "estoque/__init__.py": '"""Controle de estoque."""\n',
    "estoque/produto.py": _d('''
        from numbers import Real


        def _inteiro(valor):
            return isinstance(valor, int) and not isinstance(valor, bool)


        class Produto:
            def __init__(self, codigo, nome, preco, quantidade=0):
                if not isinstance(codigo, str) or not codigo.strip():
                    raise ValueError("código deve ser um texto não vazio")
                if isinstance(preco, bool) or not isinstance(preco, Real) or preco <= 0:
                    raise ValueError("preço deve ser um número maior que zero")
                if not _inteiro(quantidade) or quantidade < 0:
                    raise ValueError("quantidade deve ser um inteiro maior ou igual a zero")
                self.codigo = codigo
                self.nome = nome
                self.preco = float(preco)
                self.quantidade = quantidade
    '''),
    "estoque/estoque.py": _d('''
        from .produto import _inteiro


        class EstoqueInsuficiente(Exception):
            pass


        def _qtd(qtd):
            if not _inteiro(qtd) or qtd <= 0:
                raise ValueError("quantidade deve ser um inteiro maior que zero")
            return qtd


        class Estoque:
            def __init__(self):
                self._produtos = {}

            def adicionar(self, produto):
                if produto.codigo in self._produtos:
                    raise ValueError(f"código repetido: {produto.codigo}")
                self._produtos[produto.codigo] = produto

            def produto(self, codigo):
                if codigo not in self._produtos:
                    raise KeyError(codigo)
                return self._produtos[codigo]

            def produtos(self):
                return list(self._produtos.values())

            def entrada(self, codigo, qtd):
                p = self.produto(codigo)
                p.quantidade += _qtd(qtd)

            def saida(self, codigo, qtd):
                p = self.produto(codigo)
                qtd = _qtd(qtd)
                if qtd > p.quantidade:
                    raise EstoqueInsuficiente(f"{codigo}: saldo {p.quantidade}, pedido {qtd}")
                p.quantidade -= qtd

            def saldo(self, codigo):
                return self.produto(codigo).quantidade

            def valor_total(self):
                return round(sum(p.preco * p.quantidade for p in self._produtos.values()), 2)

            def abaixo_do_minimo(self, minimo):
                return sorted(c for c, p in self._produtos.items() if p.quantidade < minimo)
    '''),
    "estoque/pedidos.py": _d('''
        def processar_pedido(estoque, itens):
            antes = {}
            total = 0.0
            try:
                for codigo, qtd in itens:
                    if codigo not in antes:
                        antes[codigo] = estoque.saldo(codigo)
                    estoque.saida(codigo, qtd)
                    total += estoque.produto(codigo).preco * qtd
            except Exception:
                for codigo, saldo in antes.items():  # só houve saídas: devolve o que saiu
                    falta = saldo - estoque.saldo(codigo)
                    if falta > 0:
                        estoque.entrada(codigo, falta)
                raise
            if total > 500:
                total *= 0.9
            return round(total, 2)
    '''),
    "estoque/arquivo.py": _d('''
        import csv
        from pathlib import Path

        from .estoque import Estoque
        from .produto import Produto

        CAMPOS = ["codigo", "nome", "preco", "quantidade"]


        def salvar_csv(estoque, caminho):
            with open(Path(caminho), "w", newline="", encoding="utf-8") as f:
                escritor = csv.writer(f)
                escritor.writerow(CAMPOS)
                for p in estoque.produtos():
                    escritor.writerow([p.codigo, p.nome, p.preco, p.quantidade])


        def carregar_csv(caminho):
            estoque = Estoque()
            with open(Path(caminho), newline="", encoding="utf-8") as f:
                leitor = csv.reader(f)
                if next(leitor, None) != CAMPOS:
                    raise ValueError("linha 1: cabeçalho deve ser codigo,nome,preco,quantidade")
                for linha in leitor:
                    if not linha:
                        continue
                    try:
                        if len(linha) != len(CAMPOS):
                            raise ValueError(f"esperava {len(CAMPOS)} campos e veio {len(linha)}")
                        codigo, nome, preco, qtd = linha
                        estoque.adicionar(Produto(codigo, nome, float(preco), int(qtd)))
                    except ValueError as exc:
                        raise ValueError(f"linha {leitor.line_num}: {exc}") from exc
            return estoque
    '''),
}

G2 = {"calc.py": _d('''
    """Avaliador de expressões aritméticas com analisador próprio (sem eval)."""
    import math
    import sys

    DIGITOS = "0123456789"
    FUNCOES = {"abs": (abs, 1, 1), "sqrt": (math.sqrt, 1, 1), "min": (min, 1, None), "max": (max, 1, None)}


    class ErroDeExpressao(ValueError):
        def __init__(self, mensagem, posicao):
            super().__init__(f"{mensagem} (posição {posicao})")
            self.posicao = posicao


    def _tokens(expr):
        i, n, out = 0, len(expr), []
        while i < n:
            c = expr[i]
            if c.isspace():
                i += 1
            elif c in DIGITOS or (c == "." and i + 1 < n and expr[i + 1] in DIGITOS):
                j = i
                while j < n and expr[j] in DIGITOS:
                    j += 1
                if j < n and expr[j] == ".":
                    j += 1
                    while j < n and expr[j] in DIGITOS:
                        j += 1
                    out.append(("num", float(expr[i:j]), i))
                else:
                    out.append(("num", int(expr[i:j]), i))
                i = j
            elif c.isalpha() or c == "_":
                j = i
                while j < n and (expr[j].isalnum() or expr[j] == "_"):
                    j += 1
                out.append(("nome", expr[i:j], i))
                i = j
            elif expr.startswith("**", i):
                out.append(("op", "**", i))
                i += 2
            elif c in "+-*/%(),":
                out.append(("op", c, i))
                i += 1
            else:
                raise ErroDeExpressao(f"caractere inesperado {c!r}", i)
        out.append(("fim", None, n))
        return out


    class _Analisador:
        def __init__(self, expr, variaveis):
            self.toks = _tokens(expr)
            self.i = 0
            self.vars = variaveis or {}

        def _ve(self, *ops):
            tipo, valor, _ = self.toks[self.i]
            return tipo == "op" and valor in ops

        def _pega(self):
            t = self.toks[self.i]
            self.i += 1
            return t

        def _espera(self, op):
            if not self._ve(op):
                raise ErroDeExpressao(f"esperava {op!r}", self.toks[self.i][2])
            self._pega()

        def tudo(self):
            valor = self.soma()
            tipo, resto, pos = self.toks[self.i]
            if tipo != "fim":
                raise ErroDeExpressao(f"inesperado {resto!r}", pos)
            return valor

        def soma(self):
            valor = self.produto()
            while self._ve("+", "-"):
                op = self._pega()[1]
                direita = self.produto()
                valor = valor + direita if op == "+" else valor - direita
            return valor

        def produto(self):
            valor = self.unario()
            while self._ve("*", "/", "%"):
                op = self._pega()[1]
                direita = self.unario()
                if op == "*":
                    valor = valor * direita
                elif op == "/":
                    valor = valor / direita
                else:
                    valor = valor % direita
            return valor

        def unario(self):
            if self._ve("+", "-"):
                op = self._pega()[1]
                valor = self.unario()
                return valor if op == "+" else -valor
            return self.potencia()

        def potencia(self):
            base = self.primario()
            if self._ve("**"):
                self._pega()
                return base ** self.unario()  # associa à direita; o expoente pode ter sinal
            return base

        def primario(self):
            tipo, valor, pos = self._pega()
            if tipo == "num":
                return valor
            if tipo == "nome":
                if self._ve("("):
                    return self.chamada(valor, pos)
                if valor not in self.vars:
                    raise ErroDeExpressao(f"variável desconhecida: {valor}", pos)
                return self.vars[valor]
            if tipo == "op" and valor == "(":
                dentro = self.soma()
                self._espera(")")
                return dentro
            if tipo == "fim":
                raise ErroDeExpressao("expressão incompleta", pos)
            raise ErroDeExpressao(f"inesperado {valor!r}", pos)

        def chamada(self, nome, pos):
            if nome not in FUNCOES:
                raise ErroDeExpressao(f"função desconhecida: {nome}", pos)
            self._espera("(")
            args = []
            if not self._ve(")"):
                args.append(self.soma())
                while self._ve(","):
                    self._pega()
                    args.append(self.soma())
            self._espera(")")
            func, minimo, maximo = FUNCOES[nome]
            if len(args) < minimo or (maximo is not None and len(args) > maximo):
                raise ErroDeExpressao(f"{nome}: número de argumentos errado ({len(args)})", pos)
            if nome in ("min", "max") and len(args) == 1:
                return args[0]
            return func(*args)


    def avaliar(expr, variaveis=None):
        return _Analisador(expr, variaveis).tudo()


    def _numero(texto):
        try:
            return int(texto)
        except ValueError:
            return float(texto)


    def main(argv=None):
        argv = sys.argv[1:] if argv is None else argv
        if not argv:
            print('uso: python calc.py "EXPRESSAO" [nome=valor ...]', file=sys.stderr)
            return 2
        try:
            variaveis = {}
            for item in argv[1:]:
                nome, sep, valor = item.partition("=")
                if not sep or not nome.strip():
                    raise ValueError(f"variável inválida: {item!r} (use nome=valor)")
                variaveis[nome.strip()] = _numero(valor.strip())
            print(avaliar(argv[0], variaveis))
        except (ValueError, ZeroDivisionError) as exc:
            print(f"erro: {exc}", file=sys.stderr)
            return 2
        return 0


    if __name__ == "__main__":
        sys.exit(main())
''')}

G3 = {"biblioteca/emprestimos.py": _d('''
    from dataclasses import dataclass
    from datetime import date, timedelta

    PRAZO_DIAS = 14          # o empréstimo vence 14 dias depois do início
    LIMITE_POR_USUARIO = 3   # cada usuário pode ter no máximo 3 empréstimos ativos (não devolvidos)
    MULTA_POR_DIA = 2.0      # por dia depois do vencimento; devolver no dia do vencimento não tem multa
    RENOVACAO_DIAS = 7


    class ErroDeEmprestimo(Exception):
        pass


    @dataclass
    class Emprestimo:
        livro: object
        usuario: object
        inicio: date
        vencimento: date
        devolvido_em: date = None
        renovado: bool = False


    def emprestar(livro, usuario, hoje):
        """Empresta uma cópia: não empresta sem cópia disponível nem acima do limite do usuário."""
        if livro.disponiveis <= 0:
            raise ErroDeEmprestimo("sem cópias disponíveis")
        ativos = [e for e in usuario.emprestimos if e.devolvido_em is None]
        if len(ativos) >= LIMITE_POR_USUARIO:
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
        emprestimo.livro.disponiveis += 1
        return multa(emprestimo, hoje)


    def multa(emprestimo, hoje):
        """MULTA_POR_DIA por dia de atraso (zero até o dia do vencimento, inclusive)."""
        atraso = (hoje - emprestimo.vencimento).days
        return max(0, atraso) * MULTA_POR_DIA


    def renovar(emprestimo, hoje):
        if emprestimo.devolvido_em is not None:
            raise ErroDeEmprestimo("empréstimo já devolvido")
        if emprestimo.renovado:
            raise ErroDeEmprestimo("o empréstimo só pode ser renovado uma vez")
        if hoje > emprestimo.vencimento:
            raise ErroDeEmprestimo("empréstimo atrasado não pode ser renovado")
        emprestimo.vencimento += timedelta(days=RENOVACAO_DIAS)
        emprestimo.renovado = True
        return emprestimo.vencimento


    def relatorio_atrasos(usuarios, hoje):
        linhas = [(u.nome, e.livro.titulo, (hoje - e.vencimento).days)
                  for u in usuarios for e in u.emprestimos
                  if e.devolvido_em is None and hoje > e.vencimento]
        return sorted(linhas, key=lambda x: (-x[2], x[0], x[1]))
''')}

GABARITOS = {"t1-texto": T1, "t2-carrinho": T2, "t3-tarefas": T3,
             "g1-estoque": G1, "g2-calculadora": G2, "g3-biblioteca": G3}
