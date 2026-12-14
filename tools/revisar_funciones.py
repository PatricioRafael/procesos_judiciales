"""Inventario informativo de funciones extensas y cuerpos sintácticamente iguales."""
import ast
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPS = ("catalogos", "common", "core_api", "gestion_procesos", "procesos", "usuarios")


def main():
    duplicados = defaultdict(list)
    extensas = []
    for app in APPS:
        for ruta in sorted((ROOT / app).rglob("*.py")):
            if "migrations" in ruta.parts or ruta.name.startswith(("test_", "tests.")):
                continue
            arbol = ast.parse(ruta.read_text(encoding="utf-8-sig"))
            for nodo in ast.walk(arbol):
                if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                ubicacion = f"{ruta.relative_to(ROOT)}:{nodo.lineno} {nodo.name}"
                longitud = nodo.end_lineno - nodo.lineno + 1
                if longitud > 60:
                    extensas.append((longitud, ubicacion))
                if longitud >= 8:
                    duplicados[tuple(map(ast.dump, nodo.body))].append(ubicacion)
    for longitud, ubicacion in sorted(extensas, reverse=True):
        print(f"{longitud} líneas en {ubicacion}")
    grupos = [lugares for lugares in duplicados.values() if len(lugares) > 1]
    for lugares in grupos:
        print("Cuerpo repetido en " + ", ".join(lugares))
    print(f"{len(extensas)} funciones extensas y {len(grupos)} grupos de cuerpos iguales.")


if __name__ == "__main__":
    main()
