"""Evidence checks for curated links and expected recall routes."""

import re
from collections import defaultdict, deque
from pathlib import PurePosixPath


def check_routes(root, paths, checks, index):
    by_name = defaultdict(set)
    for name in paths:
        parts = name.removesuffix(".md").split("/")
        for i in range(len(parts)):
            by_name["/".join(parts[i:]).casefold()].add(name)
    todo = deque([(index, 0)])
    seen = {}
    unresolved = set()
    watch = {index, *(item["page"] for item in checks)}
    while todo:
        name, level = todo.popleft()
        if name in seen or level > 2 or name not in paths:
            continue
        seen[name] = level
        if name not in watch and (level == 2 or not (root / name).is_file()):
            continue
        txt = (root / name).read_text().split("## Reference library")[0]
        txt = re.sub(r"`[^`\n]*`", "", txt)
        for key in re.findall(r"\[\[([^\]|#\n]+)", txt):
            matches = by_name[key.removesuffix(".md").casefold()]
            if len(matches) == 1:
                todo.append((next(iter(matches)), level + 1))
            elif name in watch and not PurePosixPath(key).suffix:
                unresolved.add((name, key))
    passed = 0
    for item in checks:
        name = item["page"]
        if name in seen and all(
            x.casefold() in (root / name).read_text().casefold()
            for x in item["expected"]
        ):
            passed += 1
    return passed, len(unresolved)
