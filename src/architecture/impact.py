"""Compare static FastAPI route contracts and their consumers across snapshots."""
import re
from collections import Counter, defaultdict, deque
from dataclasses import replace

from src.architecture.analyze import DYNAMIC, Analysis, analyze, connect
from src.architecture.graph import Graph, vertex
from src.models import Snapshot

_PARAMETER = re.compile(r"\{\w+(?::(\w+))?\}")
_CALLER_LIMIT = 12


def _route_pattern(route):
    # The variable name does not change the URL. A converter can change the
    # accepted values, and a trailing slash is preserved.
    parts = []
    for segment in route.split("/"):
        parameter = _PARAMETER.fullmatch(segment)
        if parameter:
            converter = parameter[1]
            segment = "{}" if converter in {None, "str"} else "{:" + converter + "}"
        parts.append(segment)
    return "/".join(parts)


def _contract_index(services):
    index = defaultdict(list)
    for service, analysis in services:
        for route in analysis.routes:
            if not route["dynamic"]:
                key = service, route["method"], _route_pattern(route["route"])
                index[key].append(route)
    return index


def _route_evidence(service, route):
    fields = ("method", "route", "path", "line", "end", "via", "function")
    return {"service": service, **{key: route[key] for key in fields}}


def _call_evidence(names, edge):
    call = edge["call"]
    target = edge.get("target")
    kind = edge.get("kind", "http")
    return {
        "service": names[edge["source"]],
        "target": names[target] if target is not None else None,
        "path": call["path"],
        "line": call["line"],
        "end": call["end"],
        "function": call["function"],
        "method": call["method"] if kind == "http" else kind.upper(),
        "url": call["url"] if kind == "http" else edge["handler"]["function"],
        "kind": kind,
    }


def _graph_summary(names, graph):
    matched = [_call_evidence(names, edge) for edge in graph.links[:graph.http_count]]
    unresolved = [{**_call_evidence(names, edge), "reason": edge["reason"]}
                  for edge in graph.unresolved]
    return {
        "matched": len(matched),
        "unresolved": len(unresolved),
        "calls": matched + unresolved,
        "routes": [_route_evidence(name, route) for name, analysis in graph.services
                   for route in analysis.routes if not route["dynamic"]],
    }


def _retired_requests(before, after):
    """Resolve the new call sites using the old route table."""
    unmatched = {id(edge["call"]) for edge in after.unresolved
                 if edge["reason"] == "No matching FastAPI method and path"}
    if not unmatched:
        return {}
    candidates = [
        (host, replace(old, calls=[call for call in new.calls if id(call) in unmatched]))
        for (host, old), (_, new) in zip(before.services, after.services, strict=True)
    ]
    retired, _ = connect(candidates)
    by_route = defaultdict(list)
    for edge in retired:
        by_route[id(edge["handler"])].append(dict(edge, kind="http"))
    return by_route


def service_rounds(items, service):
    """Give each service one slot before sampling repeat sites."""
    groups = defaultdict(deque)
    for item in items:
        groups[service(item)].append(item)
    active = deque(groups.values())
    while active:
        group = active.popleft()
        yield group.popleft()
        if group:
            active.append(group)


def _impact_callers(names, after, direct):
    """Follow callers of the functions still issuing the retired requests."""
    result = []
    expanded, visited = set(), set()
    pending = deque((edge, 1) for edge in service_rounds(direct, lambda e: e["source"]))
    while pending:
        edge, depth = pending.popleft()
        # Direct edges came from the old route table and have no current edge ID.
        if depth > 1:
            if edge["id"] in visited:
                continue
            visited.add(edge["id"])
        if len(result) == _CALLER_LIMIT:
            return result, True
        result.append({**_call_evidence(names, edge), "depth": depth})
        node = vertex(edge, True)
        if node in expanded:
            continue
        expanded.add(node)
        pending.extend((after.links[i], depth + 1)
                       for i in after.incoming.get(node, ())
                       if after.links[i]["kind"] != "import")
    return result, False


def _notes(version, graph):
    for service, analysis in graph.services:
        for warning in dict.fromkeys(analysis.warnings):
            yield f"{version} · {service}: {warning}"
    reasons = Counter(edge["reason"] for edge in graph.unresolved)
    for reason, count in reasons.items():
        if reason == "No matching FastAPI method and path":
            continue  # Expected missing requests already appear in the call map.
        label = "request" if count == 1 else "requests"
        yield f"{version} has {count} unresolved HTTP {label}. {reason}."


def compare(before: dict[str, Snapshot], after: dict[str, Snapshot]) -> dict:
    """Compare two sets of snapshots keyed by the same service hosts.

    Removed route locations refer to before. Added routes and impacted call
    sites refer to after. All evidence comes from static analysis.
    """
    if not before or before.keys() != after.keys():
        raise ValueError("Compare the same services and hosts in both versions.")
    prior = {name: analyze(snapshot) for name, snapshot in before.items()}
    current = {name: prior[name] if before[name] == snapshot else analyze(snapshot)
               for name, snapshot in after.items()}
    return compare_analyses(prior, current)


def compare_analyses(before: dict[str, Analysis], after: dict[str, Analysis]) -> dict:
    """Reuse cached analyses for pinned workspace services."""
    if not before or before.keys() != after.keys():
        raise ValueError("Compare the same services and hosts in both versions.")
    names = list(before)
    prior = list(before.items())
    current = [(name, after[name]) for name in names]
    before_graph, after_graph = Graph(prior), Graph(current)
    old_routes, new_routes = _contract_index(prior), _contract_index(current)
    retired = _retired_requests(before_graph, after_graph)
    warnings = [*_notes("Before", before_graph), *_notes("After", after_graph)]
    suffixes = defaultdict(set)
    empty_suffix_prefixes = defaultdict(set)
    for service, analysis in current:
        for route in analysis.routes:
            if route["dynamic"]:
                suffix = route["route"].rsplit(DYNAMIC, 1)[-1]
                if suffix:
                    suffixes[service, route["method"]].add(_route_pattern(suffix).removeprefix("/"))
                else:
                    prefix = route["route"].split(DYNAMIC, 1)[0]
                    empty_suffix_prefixes[service, route["method"]].add(_route_pattern(prefix))

    removed, added, uncertain = [], [], []
    for key, routes in old_routes.items():
        service, method, pattern = key
        if len(routes) > 1:
            warnings.append(f"Before · {service}: multiple definitions for {method} {pattern}.")
        elif key not in new_routes:
            route = routes[0]
            callers, truncated = _impact_callers(names, after_graph, retired.get(id(route), ()))
            evidence = {**_route_evidence(service, route), "callers": callers}
            candidates = suffixes.get((service, method), ())
            prefixes = empty_suffix_prefixes.get((service, method), ())
            matching_suffix = candidates and any(
                pattern[i+1:] in candidates for i, char in enumerate(pattern) if char == "/"
            )
            matching_prefix = prefixes and (
                pattern in prefixes or any(
                    pattern[:i] in prefixes or pattern[:i+1] in prefixes
                    for i, char in enumerate(pattern) if char == "/"
                )
            )
            if matching_suffix or matching_prefix:
                uncertain.append(evidence)
                warnings.append(f"{service} · {method} {route['route']}: unresolved prefix; removal uncertain.")
            else:
                removed.append(evidence)
            if truncated:
                warnings.append(f"{service} · {method} {route['route']}: caller list truncated.")
    for key, routes in new_routes.items():
        service, method, pattern = key
        if len(routes) > 1:
            warnings.append(f"After · {service}: multiple definitions for {method} {pattern}.")
        elif key not in old_routes:
            added.append(_route_evidence(service, routes[0]))
    return {
        "before": _graph_summary(names, before_graph),
        "after": _graph_summary(names, after_graph),
        "removed": removed,
        **({"uncertain_removed": uncertain} if uncertain else {}),
        "added": added,
        "warnings": warnings,
    }
