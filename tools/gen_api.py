#!/usr/bin/env python3
"""Build the API reference pages from the docstrings.

Walks what each public module exports and writes one page per module in
``docs/api/``. It needs nothing but the installed package.

Usage, from the repository root: ``uv run python tools/gen_api.py``. With
``--check`` it writes nothing and fails if a public class or function has no
docstring.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "api"
PACKAGE = "tor_session_manager"
# Keep in step with API_MODULES in docs/.vitepress/config.mts.
MODULES = [
    "tor_session_manager",
    "tor_session_manager.control",
    "tor_session_manager.exceptions",
]
FRONT_MATTER = "---\neditLink: false\nlastUpdated: false\n---\n\n"


def public_names(module: ModuleType) -> list[str]:
    names = getattr(module, "__all__", None)
    if names is None:
        names = [
            name
            for name, thing in vars(module).items()
            if not name.startswith("_")
            and getattr(thing, "__module__", None) == module.__name__
        ]
    return sorted(names)


def docstring(thing: object) -> str:
    """The object's own docstring, not the one ``dataclass`` makes up."""
    if inspect.isclass(thing):
        text = thing.__dict__.get("__doc__")
        if (
            text
            and dataclasses.is_dataclass(thing)
            and text.startswith(f"{thing.__name__}(")
        ):
            return ""
        return inspect.cleandoc(text) if text else ""
    return inspect.getdoc(thing) or ""


def signature(name: str, thing: object) -> str:
    if not callable(thing):
        return name
    try:
        described = inspect.signature(thing)
    except (TypeError, ValueError):
        return name
    parameters = list(described.parameters.values())
    returns = described.return_annotation
    if inspect.isclass(thing) or returns is inspect.Signature.empty:
        suffix = ""
    else:
        text = (
            returns if isinstance(returns, str) else inspect.formatannotation(returns)
        )
        suffix = f" -> {text}"
    if len(parameters) <= 1:
        return f"{name}({', '.join(str(p) for p in parameters)}){suffix}"
    lines, keyword_only = [], False
    for parameter in parameters:
        if parameter.kind is parameter.KEYWORD_ONLY and not keyword_only:
            lines.append("    *,")
            keyword_only = True
        if parameter.kind is parameter.VAR_POSITIONAL:
            keyword_only = True
        lines.append(f"    {parameter},")
    return f"{name}(\n" + "\n".join(lines) + f"\n){suffix}"


def code(text: str) -> str:
    return f"```py\n{text}\n```\n"


def prose(text: str) -> str:
    # Docstrings are written as plain text with indented sections (Args,
    # Returns, Example), so they are shown as written. `v-pre`: a docstring is
    # not a template, even when it has braces.
    return f"::: v-pre\n```text\n{text}\n```\n:::\n" if text else ""


def render_class(name: str, thing: type) -> tuple[str, list[str]]:
    plain = issubclass(thing, BaseException) and "__init__" not in thing.__dict__
    head = f"class {name}" if plain else f"class {signature(name, thing)}"
    if issubclass(thing, BaseException):
        bases = ", ".join(base.__name__ for base in thing.__bases__)
        head = (
            head.replace(f"class {name}", f"class {name}({bases})", 1)
            if plain
            else head
        )
    parts = [f"## {name}\n", code(head), prose(docstring(thing))]
    missing = []
    for method_name, method in inspect.getmembers(thing):
        if method_name.startswith("_"):
            continue
        own = any(method_name in vars(base) for base in thing.__mro__[:-1])
        if not own or issubclass(thing, BaseException):
            continue
        if isinstance(inspect.getattr_static(thing, method_name), property):
            parts.append(f"### {name}.{method_name}\n")
            parts.append(code(f"{method_name}  # property"))
        elif inspect.isroutine(method):
            parts.append(f"### {name}.{method_name}\n")
            parts.append(code(signature(method_name, method)))
        else:
            continue
        text = inspect.getdoc(method) or ""
        parts.append(prose(text))
        if not text:
            missing.append(f"{name}.{method_name}")
    return "\n".join(part for part in parts if part), missing


def render_module(module_name: str) -> tuple[str, list[str]]:
    module = importlib.import_module(module_name)
    functions, classes, others, missing = [], [], [], []
    for name in public_names(module):
        thing = getattr(module, name)
        home = getattr(thing, "__module__", None) or ""
        if inspect.isclass(thing) and not home.startswith(PACKAGE):
            # A name kept for another library's class: show where it points.
            others.append(
                f"## {name}\n\n" + code(f"{name} = {home}.{thing.__qualname__}")
            )
            continue
        if inspect.isclass(thing):
            page, without = render_class(name, thing)
            classes.append(page)
            missing += [f"{module_name}.{item}" for item in without]
        elif inspect.isroutine(thing):
            parts = (
                f"## {name}\n",
                code(signature(name, thing)),
                prose(docstring(thing)),
            )
            functions.append("\n".join(part for part in parts if part))
        else:
            others.append(f"## {name}\n\n" + code(f"{name} = {thing!r}"))
            continue
        if not docstring(thing):
            missing.append(f"{module_name}.{name}")
    page = [FRONT_MATTER + f"# `{module_name}`\n", prose(inspect.getdoc(module) or "")]
    page.append(code(f"from {module_name} import ..."))
    page += classes + functions + others
    return "\n".join(part for part in page if part), missing


def main() -> int:
    check = "--check" in sys.argv[1:]
    pages, missing = {}, []
    for module_name in MODULES:
        pages[module_name], without = render_module(module_name)
        missing += without
    if check:
        if missing:
            print("Without a docstring:", *missing, sep="\n  ")
            return 1
        print("Everything public has a docstring.")
        return 0
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    rows = []
    for module_name, page in pages.items():
        (OUT / f"{module_name}.md").write_text(page, encoding="utf-8")
        module_doc = inspect.getdoc(importlib.import_module(module_name)) or ""
        summary = module_doc.split("\n\n")[0].replace("\n", " ")
        rows.append(f"| [`{module_name}`]({module_name}.md) | {summary} |")
    index = FRONT_MATTER + "# Referencia de la API\n\n"
    index += (
        "Sale de los docstrings del código, una página por módulo público. Los "
        "docstrings están en inglés.\n\n"
    )
    index += "| Módulo | Qué trae |\n|---|---|\n" + "\n".join(rows) + "\n"
    (OUT / "index.md").write_text(index, encoding="utf-8")
    print(f"API reference written to {OUT.relative_to(ROOT)}")
    if missing:
        print(f"{len(missing)} public names have no docstring (see --check).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
