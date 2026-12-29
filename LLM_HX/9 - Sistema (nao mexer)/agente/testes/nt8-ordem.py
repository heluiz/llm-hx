"""Ordem dos parametros na regiao gerada (nt8-compilar). Rodar na distro: python3 nt8-ordem.py <nt8-compilar.py>"""
import importlib.util
import sys

spec = importlib.util.spec_from_file_location("nt8", sys.argv[1])
nt8 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nt8)

PROPS = ("public class X : Indicator\n{\n[Range(2, 9), NinjaScriptProperty]\n[Display(Order = 0)]\npublic int Periodo { get; set; }\n"
         "[Browsable(false)]\npublic Series<double> Media => Values[0];\n"
         "[NinjaScriptProperty]\npublic double Multiplicador\n{ get; set; }\n}\n#region NinjaScript generated code.\n")
assert nt8.ordem_trocada(PROPS + "public X X(int periodo, double multiplicador)") is None
assert nt8.ordem_trocada(PROPS + "public X X(double multiplicador, int periodo)") == (["Periodo", "Multiplicador"], ["multiplicador", "periodo"])
assert nt8.ordem_trocada(PROPS + "public X X(int outro)") is None      # nomes diferentes: o compilador decide
assert nt8.ordem_trocada("public class X : Indicator { }") is None     # sem regiao gerada
print("nt8-ordem: ok")
