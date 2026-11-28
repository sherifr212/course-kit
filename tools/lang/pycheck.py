#!/usr/bin/env python3
"""Check a Python snippet the way a compiler would: it must parse, and every absolute import must resolve in the
interpreter that runs this script (a profile's virtual environment, with the course's pinned requirements).

  pycheck.py <file.py>

Used by Python compile-check profiles (course.json compile_check.profiles, check: ["{venv_python}", "{kit}/tools/lang/pycheck.py", "{file}"]).
Prints each problem as  <file>:<line>: <message>  and exits 1 if there is any.
"""
import ast
import importlib.util
import sys


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(path)))  # modules beside the snippet
    source = open(path, encoding="utf-8").read()
    try:
        tree = ast.parse(source, filename=path)
        compile(tree, path, "exec")
    except SyntaxError as e:
        print(f"{path}:{e.lineno}: syntax error: {e.msg}")
        sys.exit(1)
    problems = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        for name in names:
            top = name.split(".")[0]
            try:
                found = importlib.util.find_spec(top) is not None
            except (ImportError, ValueError):
                found = False
            if not found:
                problems.append(f"{path}:{node.lineno}: import '{name}' does not resolve (add the package to the profile's requirements)")
    for p in problems:
        print(p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
