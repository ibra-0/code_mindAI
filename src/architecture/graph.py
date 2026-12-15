"""One static graph for the map, dependency trails and evidence selection."""
from collections import defaultdict, deque
from dataclasses import dataclass

from src.architecture.analyze import Analysis, connect


@dataclass(frozen=True)
class Anchor:
    repo: int
    path: str
    line: int = 1
    route: int | None = None


def vertex(link, outbound):
    """Function identity includes its definition line. Imports connect entire modules."""
    site = link["call" if outbound else "handler"]
    repo = link["source" if outbound else "target"]
    scope = site.get("scope") if outbound else site.get("scope", site.get("line"))
    return repo, site["path"], None if link["kind"] == "import" else scope or 0


class Graph:
    def __init__(self, services: list[tuple[str, Analysis]]):
        self.services = services
        http, self.unresolved = connect(services)
        self.links = [dict(edge, kind="http") for edge in http]
        self.http_count = len(http)
        for repo, (_, analysis) in enumerate(services):
            for edge in analysis.functions:
                kind = "depends" if edge["call"].get("dependency") else "call"
                self.links.append(dict(edge, kind=kind, source=repo, target=repo))
            for edge in analysis.imports:
                self.links.append(dict(kind="import", source=repo, target=repo, call=edge["source"],
                                       handler={"path": edge["target"], "line": 1, "end": 1}))
        self.outgoing, self.incoming = defaultdict(list), defaultdict(list)
        self.files = defaultdict(list)
        for idx, link in enumerate(self.links):
            link["id"] = idx
            for outbound, index in ((True, self.outgoing), (False, self.incoming)):
                key = vertex(link, outbound)
                index[key].append(idx)
                self.files[key[:2]].append(idx)
        for ids in self.outgoing.values():
            ids.sort(key=lambda idx: self.links[idx]["call"]["line"])

    def neighbors(self, repo, path, start, end):
        """Require a site inside the span. Unrelated imports can swamp useful context."""
        def priority(idx):
            link = self.links[idx]
            for key, side in (("source", "call"), ("target", "handler")):
                site = link[side]
                if link[key] != repo or site["path"] != path:
                    continue
                if start <= site["line"] <= end or start <= (site.get("scope") or 0) <= end:
                    return 0 if link["kind"] != "import" else 1
            return 2
        ids = dict.fromkeys(self.files.get((repo, path), []))
        return [i for i in sorted(ids, key=priority) if priority(i) < 2]

    def trail(self, anchor: Anchor, impact: bool = False, limit: int = 12):
        """BFS gives minimum hop counts. Never infer a chronological trace from syntax."""
        index = self.incoming if impact else self.outgoing
        repo, path = anchor.repo, anchor.path
        route = None
        if anchor.route is not None:
            routes = self.services[repo][1].routes
            if anchor.route >= len(routes) or routes[anchor.route]["path"] != path:
                raise ValueError("Choose a route in the selected file.")
            route = routes[anchor.route]
        site = route or {"path": path, "line": anchor.line, "end": anchor.line}
        root = (repo, path, route["scope"] if route else None)
        steps = [dict(repo=repo, site=site, depth=0, edge=None)]
        initial = index.get(root, [])
        if route and impact:
            initial = [i for i in initial if self.links[i]["kind"] != "http"
                       or self.links[i]["handler"] == route]
        if not route:
            # A file-level change can affect its imports and named functions.
            initial = list(dict.fromkeys(i for i in self.files[repo, path]
                                        if vertex(self.links[i], not impact)[:2] == (repo, path)))
        elif not initial and not impact:
            initial = index.get((repo, path, None), [])
        queue = deque((i, 1) for i in initial)
        seen, expanded = set(), {root}
        while queue:
            edge, depth = queue.popleft()
            if edge in seen:
                continue
            if len(steps) >= limit + 1:
                return {"steps": steps, "truncated": True}
            seen.add(edge)
            link = self.links[edge]
            node = vertex(link, impact)
            steps.append(dict(repo=node[0], site=link["call" if impact else "handler"],
                              depth=depth, edge=edge))
            if node not in expanded:
                expanded.add(node)
                queue.extend((i, depth + 1) for i in index.get(node, []))
        return {"steps": steps, "truncated": False}
