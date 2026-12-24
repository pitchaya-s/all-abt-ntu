"""Terminal and machine-readable rendering of service results."""

import json
import re
from dataclasses import asdict, is_dataclass

from pydantic import BaseModel
from rich.console import Console
from rich.tree import Tree

from .common import printable
from .renderers.common import add_tree

# json.dumps escapes the other control characters itself.
_UNESCAPED = re.compile(r"[\x7f-\x9f]")


def plain(value):
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    return value


def render(value, json_output: bool = False, *, presenter=None) -> None:
    data = plain(value)
    if json_output:
        text = json.dumps(data, default=str, ensure_ascii=False)
        print(_UNESCAPED.sub(lambda found: f"\\u{ord(found[0]):04x}", text))
        return
    data = printable(data)
    console = Console(markup=False, emoji=False)
    if presenter is not None:
        presenter(console, data)
    elif isinstance(data, (dict, list)):
        # Without a view of its own, a result is shown whole.
        tree = Tree("Result")
        add_tree(tree, data)
        console.print(tree)
    else:
        console.print(data)
