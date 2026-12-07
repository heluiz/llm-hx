"""Tarefas do benchmark (cenários A–D).

Cada tarefa tem o mesmo pedido para todos os cenários, os arquivos iniciais e TESTES OCULTOS:
eles só entram na pasta depois que o cenário termina (em _hx_bench/), para ninguém ajustar o
código aos testes nem apagá-los. Tudo usa só Python + pytest (já instalados na distro).

Dois grupos: as 3 tarefas PEQUENAS (t1–t3, o conjunto de sempre e o padrão) e as 3 GRANDES
(g1–g3, em suite_grandes.py), em que o trabalho dos agentes locais pesa mais.
"""

from __future__ import annotations

from .suite_grandes import TASKS_GRANDES

CHECK_DIR = "_hx_bench"
HIDDEN_CMD = f"python3 -m pytest -q -p no:cacheprovider {CHECK_DIR}"
VISIBLE_CMD = f"python3 -m pytest -q -p no:cacheprovider --ignore={CHECK_DIR}"

TASKS_PEQUENAS: list[dict] = [
    {
        "id": "t1-texto",
        "titulo": "Função nova com testes (simples)",
        "nivel": "simples",
        "grupo": "pequena",
        "pedido": (
            "Crie o módulo texto.py com duas funções: (1) slugify(s) que converte um texto em slug: "
            "tudo minúsculo, sem acentos (á→a, ç→c, ã→a...), qualquer sequência de caracteres que não seja "
            "letra ou número vira um único hífen, e sem hífen no começo ou no fim; (2) contar_palavras(s), que "
            "devolve um dicionário palavra→quantidade, ignorando maiúsculas/minúsculas e pontuação. "
            "Crie também test_texto.py com testes pytest e rode os testes."),
        "arquivos": {"README.md": "# Utilidades de texto\n"},
        "ocultos": {
            "test_oculto_texto.py": (
                "from texto import contar_palavras, slugify\n\n\n"
                "def test_slug_basico():\n    assert slugify('Olá, Mundo!') == 'ola-mundo'\n\n\n"
                "def test_slug_acentos_e_espacos():\n    assert slugify('Ação  e   Reação') == 'acao-e-reacao'\n\n\n"
                "def test_slug_bordas():\n    assert slugify('  --Já é 2026!!  ') == 'ja-e-2026'\n\n\n"
                "def test_slug_vazio():\n    assert slugify('') == ''\n\n\n"
                "def test_contar_palavras():\n"
                "    assert contar_palavras('A casa, a CASA; o gato.') == {'a': 2, 'casa': 2, 'o': 1, 'gato': 1}\n"),
        },
    },
    {
        "id": "t2-carrinho",
        "titulo": "Correção de bugs sem mexer nos testes (média)",
        "nivel": "media",
        "grupo": "pequena",
        "pedido": (
            "Os testes de test_carrinho.py estão falhando. Corrija carrinho.py para que todos passem, sem alterar "
            "os testes. Regras do negócio: o subtotal considera a quantidade de cada item; o cupom DESC10 dá 10% de "
            "desconto sobre o subtotal; o frete é grátis quando o subtotal (já com desconto) passa de 200, senão o "
            "frete é 15. Cupom desconhecido é ignorado. Rode os testes no final."),
        "arquivos": {
            "carrinho.py": (
                '"""Carrinho de compras simples."""\n\n\n'
                "class Carrinho:\n"
                "    def __init__(self):\n"
                "        self.itens = []  # (nome, preco_unitario, quantidade)\n\n"
                "    def adicionar(self, nome, preco, quantidade=1):\n"
                "        if quantidade <= 0:\n"
                "            raise ValueError('quantidade deve ser positiva')\n"
                "        self.itens.append((nome, preco, quantidade))\n\n"
                "    def subtotal(self):\n"
                "        return sum(preco for _, preco, _ in self.itens)\n\n"
                "    def total(self, cupom=None):\n"
                "        sub = self.subtotal()\n"
                "        if cupom == 'DESC10':\n"
                "            sub = sub - 10\n"
                "        if sub > 200:\n"
                "            frete = 0\n"
                "        else:\n"
                "            frete = 15\n"
                "        return round(sub + frete, 2)\n"),
            "test_carrinho.py": (
                "from carrinho import Carrinho\n\n\n"
                "def test_subtotal_considera_quantidade():\n"
                "    c = Carrinho()\n    c.adicionar('caneta', 2.5, 4)\n    assert c.subtotal() == 10.0\n\n\n"
                "def test_cupom_desc10_e_percentual():\n"
                "    c = Carrinho()\n    c.adicionar('livro', 100.0, 1)\n    assert c.total('DESC10') == 105.0\n\n\n"
                "def test_frete_gratis_acima_de_200():\n"
                "    c = Carrinho()\n    c.adicionar('monitor', 250.0)\n    assert c.total() == 250.0\n"),
        },
        "ocultos": {
            "test_oculto_carrinho.py": (
                "import pytest\n\nfrom carrinho import Carrinho\n\n\n"
                "def test_varios_itens():\n"
                "    c = Carrinho()\n    c.adicionar('a', 10.0, 3)\n    c.adicionar('b', 5.5, 2)\n"
                "    assert c.subtotal() == 41.0\n\n\n"
                "def test_desconto_antes_do_frete():\n"
                "    c = Carrinho()\n    c.adicionar('x', 220.0)\n    assert c.total('DESC10') == 213.0\n\n\n"
                "def test_cupom_desconhecido_ignorado():\n"
                "    c = Carrinho()\n    c.adicionar('x', 50.0)\n    assert c.total('XYZ') == 65.0\n\n\n"
                "def test_quantidade_invalida():\n"
                "    c = Carrinho()\n    with pytest.raises(ValueError):\n        c.adicionar('x', 1.0, 0)\n\n\n"
                "def test_testes_originais_intactos():\n"
                "    texto = open('test_carrinho.py', encoding='utf-8').read()\n"
                "    assert \"c.total('DESC10') == 105.0\" in texto and 'c.subtotal() == 10.0' in texto\n"),
        },
    },
    {
        "id": "t3-tarefas",
        "titulo": "Recurso novo em CLI com persistência e documentação (média/alta)",
        "nivel": "alta",
        "grupo": "pequena",
        "pedido": (
            "Adicione ao tarefas.py: (1) a opção --concluir ID, que marca a tarefa como feita e imprime "
            "'concluida #ID' (se o ID não existir, imprime 'tarefa #ID não encontrada' na saída de erro e retorna "
            "código 1); (2) a opção --pendentes, usada junto com --listar, que mostra só as tarefas não feitas. "
            "Mantenha o formato atual da listagem. Atualize o README.md com as novas opções, crie testes para os "
            "novos comportamentos e rode todos os testes."),
        "arquivos": {
            "tarefas.py": (
                '"""Gerenciador de tarefas em linha de comando (dados em tarefas.json)."""\n'
                "import argparse\nimport json\nimport os\nimport sys\n\n"
                "ARQUIVO = os.environ.get('TAREFAS_ARQUIVO', 'tarefas.json')\n\n\n"
                "def carregar():\n"
                "    if not os.path.exists(ARQUIVO):\n        return []\n"
                "    with open(ARQUIVO, encoding='utf-8') as f:\n        return json.load(f)\n\n\n"
                "def salvar(tarefas):\n"
                "    with open(ARQUIVO, 'w', encoding='utf-8') as f:\n"
                "        json.dump(tarefas, f, ensure_ascii=False, indent=2)\n\n\n"
                "def main(argv=None):\n"
                "    p = argparse.ArgumentParser(prog='tarefas')\n"
                "    p.add_argument('--adicionar', metavar='TEXTO')\n"
                "    p.add_argument('--listar', action='store_true')\n"
                "    a = p.parse_args(argv)\n"
                "    tarefas = carregar()\n"
                "    if a.adicionar:\n"
                "        novo_id = max((t['id'] for t in tarefas), default=0) + 1\n"
                "        tarefas.append({'id': novo_id, 'texto': a.adicionar, 'feita': False})\n"
                "        salvar(tarefas)\n"
                "        print(f'adicionada #{novo_id}')\n"
                "    if a.listar:\n"
                "        for t in tarefas:\n"
                "            print(f\"[{'x' if t['feita'] else ' '}] #{t['id']} {t['texto']}\")\n"
                "    return 0\n\n\n"
                "if __name__ == '__main__':\n    sys.exit(main())\n"),
            "test_tarefas.py": (
                "import tarefas\n\n\n"
                "def test_adicionar_e_listar(tmp_path, monkeypatch, capsys):\n"
                "    monkeypatch.setattr(tarefas, 'ARQUIVO', str(tmp_path / 't.json'))\n"
                "    tarefas.main(['--adicionar', 'comprar pão'])\n"
                "    tarefas.main(['--listar'])\n"
                "    out = capsys.readouterr().out\n"
                "    assert 'adicionada #1' in out and '[ ] #1 comprar pão' in out\n"),
            "README.md": (
                "# tarefas\n\nUso:\n\n    python3 tarefas.py --adicionar \"texto\"\n    python3 tarefas.py --listar\n"),
        },
        "ocultos": {
            "test_oculto_tarefas.py": (
                "import tarefas\n\n\n"
                "def _usar(tmp_path, monkeypatch):\n"
                "    monkeypatch.setattr(tarefas, 'ARQUIVO', str(tmp_path / 't.json'))\n\n\n"
                "def test_concluir(tmp_path, monkeypatch, capsys):\n"
                "    _usar(tmp_path, monkeypatch)\n"
                "    tarefas.main(['--adicionar', 'a'])\n    tarefas.main(['--adicionar', 'b'])\n"
                "    assert tarefas.main(['--concluir', '1']) in (0, None)\n"
                "    tarefas.main(['--listar'])\n"
                "    out = capsys.readouterr().out\n"
                "    assert 'concluida #1' in out and '[x] #1 a' in out and '[ ] #2 b' in out\n\n\n"
                "def test_pendentes(tmp_path, monkeypatch, capsys):\n"
                "    _usar(tmp_path, monkeypatch)\n"
                "    for t in ('a', 'b', 'c'):\n        tarefas.main(['--adicionar', t])\n"
                "    tarefas.main(['--concluir', '2'])\n    capsys.readouterr()\n"
                "    tarefas.main(['--listar', '--pendentes'])\n"
                "    out = capsys.readouterr().out\n"
                "    assert '#1 a' in out and '#3 c' in out and '#2 b' not in out\n\n\n"
                "def test_concluir_inexistente(tmp_path, monkeypatch, capsys):\n"
                "    _usar(tmp_path, monkeypatch)\n"
                "    assert tarefas.main(['--concluir', '99']) == 1\n"
                "    assert 'não encontrada' in capsys.readouterr().err\n\n\n"
                "def test_readme_documenta():\n"
                "    texto = open('README.md', encoding='utf-8').read()\n"
                "    assert '--concluir' in texto and '--pendentes' in texto\n"),
        },
    },
]


TASKS: list[dict] = TASKS_PEQUENAS + TASKS_GRANDES

# o que se digita para escolher um grupo (-Tarefas grandes, --tarefas pequenas); "todas" junta os dois
GRUPOS = {"pequenas": "pequena", "pequena": "pequena", "grandes": "grande", "grande": "grande"}
TODAS = ("todas", "todos")
PADRAO = "pequenas"
NOMES_GRUPOS = {"pequena": "Tarefas pequenas", "grande": "Tarefas grandes", "outra": "Outras tarefas"}


def get(task_id: str) -> dict:
    for t in TASKS:
        if t["id"] == task_id:
            return t
    raise KeyError(f"tarefa de benchmark desconhecida: {task_id} (use pequenas, grandes, todas ou o id de uma tarefa)")


def grupo_de(task_id: str) -> str:
    for t in TASKS:
        if t["id"] == task_id:
            return t["grupo"]
    return "outra"


def ids_do_grupo(grupo: str) -> list[str]:
    return [t["id"] for t in TASKS if t["grupo"] == grupo]


def select(spec: list[str] | str | None) -> list[dict]:
    """Ids e/ou grupos (pequenas, grandes, todas), na ordem pedida e sem repetir. Vazio = as pequenas."""
    if isinstance(spec, str):
        spec = spec.split(",")
    itens = [str(x).strip() for x in (spec or []) if str(x).strip()]
    escolhidas: list[dict] = []
    for item in itens or [PADRAO]:
        chave = item.lower()
        if chave in TODAS:
            grupo = TASKS
        elif chave in GRUPOS:
            grupo = [t for t in TASKS if t["grupo"] == GRUPOS[chave]]
        else:
            grupo = [get(item)]
        for t in grupo:
            if all(t["id"] != e["id"] for e in escolhidas):
                escolhidas.append(t)
    return escolhidas


def public(task: dict) -> dict:
    """O que os scripts dos cenários A/B recebem (sem os testes ocultos)."""
    return {k: task[k] for k in ("id", "titulo", "nivel", "grupo", "pedido", "arquivos")}
