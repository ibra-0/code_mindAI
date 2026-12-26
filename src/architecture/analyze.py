"""Read Python syntax without importing or executing any repository code."""
import ast
from collections import defaultdict
from dataclasses import dataclass, field
import re
from urllib.parse import urlsplit

from src.models import Snapshot

METHODS = {"get", "post", "put", "delete", "patch", "head", "options"}
DYNAMIC = "{?}"


@dataclass
class Analysis:
    imports: list[dict] = field(default_factory=list)
    functions: list[dict] = field(default_factory=list)
    routes: list[dict] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def location(path, node):
    return {"path": path, "line": node.lineno, "end": node.end_lineno or node.lineno}


def argument(call, keyword, position=None):
    if position is not None and len(call.args) > position:
        return call.args[position]
    return next((item.value for item in call.keywords if item.arg == keyword), None)


def literal(node, constants):
    """Preserve dynamic values as holes. Never interpolate the server environment."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value[:4096] if len(node.value) <= 4096 else DYNAMIC
    if isinstance(node, ast.Name):
        return constants.get(node.id, DYNAMIC)
    if isinstance(node, ast.JoinedStr):
        parts = [literal(n.value if isinstance(n, ast.FormattedValue) else n, constants)
                 for n in node.values]
        if sum(map(len, parts)) <= 4096:
            return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        value = literal(node.left, constants) + literal(node.right, constants)
        if len(value) <= 4096:
            return value
    return DYNAMIC


def qualified(node, names, module):
    if isinstance(node, ast.Name):
        return names.get(node.id, f"{module}.{node.id}")
    if isinstance(node, ast.Attribute):
        return qualified(node.value, names, module) + "." + node.attr
    return ""


def module_name(path):
    return path[:-3].replace("/", ".").removesuffix(".__init__")


def bind_imports(tree, path, modules, analysis):
    module = module_name(path)
    package = module if path.endswith("/__init__.py") else module.rpartition(".")[0]
    names = {}
    seen = set()
    top_level = set(tree.body)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        base = ""
        if isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")
                if node.level > len(parts):
                    continue
                base = ".".join(filter(None, parts[:len(parts) + 1 - node.level] + [base]))
        for item in node.names:
            full = ".".join(filter(None, [base, item.name]))
            binding = item.asname or item.name.split(".")[0]
            if node in top_level:
                names[binding] = full if item.asname or base else binding
                # A service can use an application root below the repository root.
                package_path = modules.get(full) or modules.get(base)
                if package_path:
                    root = package_path.partition("/")[0]
                    if root in {"src", "backend"} and not full.startswith(root + "."):
                        names[binding] = root + "." + names[binding]
            target = modules.get(full) or modules.get(base)
            if target and target != path and (target, node.lineno) not in seen:
                analysis.imports.append({"source": location(path, node), "target": target})
                seen.add((target, node.lineno))
    return names


def inspect_module(tree, path, modules, analysis, routers, mounts, handlers, definitions, references):
    module = module_name(path)
    names = bind_imports(tree, path, modules, analysis)
    constants = {}
    clients = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            definitions[f"{module}.{node.name}"].append(dict(function=node.name, **location(path, node)))
        if isinstance(node, ast.ClassDef):
            for method in node.body:
                if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = f"{node.name}.{method.name}"
                    definitions[f"{module}.{name}"].append(dict(function=name, **location(path, method)))

    def prefix(call, values):
        value = argument(call, "prefix")
        return literal(value, values) if value else ""

    def client_info(call, values):
        kind = qualified(call.func, names, module)
        if kind in {"httpx.Client", "httpx.AsyncClient", "requests.Session"}:
            base = argument(call, "base_url")
            return literal(base, values) if base else ""
        return None

    # Keep client aliases local to each function, even when two use the same name.
    def visit(node, bindings, values, function, scope=None, types=None):
        types = types if types is not None else {}
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
            scope = node.lineno
            bindings, values = bindings.copy(), values.copy()
            types = {}
            for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                bindings.pop(arg.arg, None)
                values[arg.arg] = DYNAMIC
                if isinstance(arg.annotation, (ast.Name, ast.Attribute)):
                    types[arg.arg] = qualified(arg.annotation, names, module)
            for default in (*node.args.defaults, *node.args.kw_defaults):
                if (isinstance(default, ast.Call)
                        and qualified(default.func, names, module) in {"fastapi.Depends", "fastapi.params.Depends"}):
                    dependency = argument(default, "dependency", 0)
                    if isinstance(dependency, (ast.Name, ast.Attribute)):
                        references.append((qualified(dependency, names, module),
                                           dict(function=function, scope=scope, dependency=True,
                                                **location(path, default))))
            for dec in node.decorator_list:
                if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                    continue
                verb = dec.func.attr
                if verb in METHODS:
                    router = qualified(dec.func.value, names, module)
                    route = literal(argument(dec, "path", 0), values)
                    handlers[router].append(dict(method=verb.upper(), route=route, scope=scope,
                                                 function=function, **location(path, dec)))
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0]
            if isinstance(target, ast.Name):
                value = node.value
                bindings.pop(target.id, None)
                types.pop(target.id, None)
                values[target.id] = literal(value, values)
                if isinstance(value, ast.Call):
                    kind = qualified(value.func, names, module)
                    if kind in {"fastapi.FastAPI", "fastapi.APIRouter", "fastapi.routing.APIRouter",
                                "fastapi.applications.FastAPI"}:
                        routers[f"{module}.{target.id}"] = (kind.endswith(".FastAPI"), prefix(value, values),
                                                           location(path, value))
                    base = client_info(value, values)
                    if base is not None:
                        bindings[target.id] = base
        if isinstance(node, (ast.With, ast.AsyncWith)):
            bindings = bindings.copy()
            for item in node.items:
                if isinstance(item.context_expr, ast.Call) and isinstance(item.optional_vars, ast.Name):
                    base = client_info(item.context_expr, values)
                    if base is not None:
                        bindings[item.optional_vars.id] = base
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)):
            owner, _, verb = qualified(node.func, names, module).rpartition(".")
            obj = node.func.value if isinstance(node.func, ast.Attribute) else None
            # Resolve only direct names and imported module attributes. Skip local
            # variables, parameters and dynamic dispatch such as self.method().
            root = node.func
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(obj, ast.Name) and obj.id in types:
                # FastAPI commonly injects a typed repository via Depends().
                references.append((f"{types[obj.id]}.{verb}", dict(function=function, scope=scope,
                                                                  **location(path, node))))
            elif (isinstance(root, ast.Name) and root.id not in values
                    and (obj is None or root.id in names) and root.id not in bindings):
                references.append((f"{owner}.{verb}", dict(function=function, scope=scope,
                                                           **location(path, node))))
            if verb == "include_router":
                child = qualified(argument(node, "router", 0), names, module)
                mounts[owner].append((child, prefix(node, values), location(path, node)))
            elif verb in METHODS or verb == "request":
                base = "" if owner in {"httpx", "requests"} else None
                if isinstance(obj, ast.Name) and obj.id in bindings:
                    base = bindings[obj.id]
                elif isinstance(obj, ast.Call):
                    base = client_info(obj, values)
                if base is not None:
                    method = literal(argument(node, "method", 0), values) if verb == "request" else verb
                    url = literal(argument(node, "url", int(verb == "request")), values)
                    if base and not url.startswith(("http://", "https://")):
                        url = base.rstrip("/") + "/" + url.lstrip("/")
                    analysis.calls.append(dict(method=method.upper(), url=url, function=function, scope=scope,
                                               column=node.col_offset, end_column=node.end_col_offset,
                                               **location(path, node)))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            children = node.body
        else:
            children = ast.iter_child_nodes(node)
        for child in children:
            visit(child, bindings, values, function, scope, types)

    visit(tree, clients, constants, "<module>")


def analyze(snapshot: Snapshot) -> Analysis:
    result = Analysis()
    routers, mounts, handlers = {}, defaultdict(list), defaultdict(list)
    definitions, references = defaultdict(list), []
    modules = {module_name(f.path): f.path for f in snapshot.files if f.path.lower().endswith(".py")}
    aliases = defaultdict(list)
    for key, path in modules.items():
        root, _, suffix = key.partition(".")
        if root in {"src", "backend"} and suffix:
            aliases[suffix].append(path)
    for key, candidates in aliases.items():
        if len(candidates) == 1:
            modules.setdefault(key, candidates[0])
    for file in snapshot.files:
        if not file.path.lower().endswith(".py"):
            continue
        try:
            tree = ast.parse(file.text)
            inspect_module(tree, file.path, modules, result, routers, mounts, handlers, definitions, references)
        except (SyntaxError, ValueError, RecursionError):
            result.warnings.append(f"Could not fully parse {file.path}")

    for name, call in references:
        matches = definitions.get(name, [])
        if len(matches) == 1:
            result.functions.append(dict(call=call, handler=matches[0]))

    # Expand only handlers reachable from FastAPI(), including nested imported routers.
    stack = [(key, "", (), []) for key, (app, _, _) in routers.items() if app]
    budget = 10000
    while stack and budget > 0:
        key, parent, ancestors, via = stack.pop()
        budget -= 1
        if key in ancestors or key not in routers or len(ancestors) >= 32:
            result.warnings.append(f"Unresolved or cyclic router: {key}")
            continue
        _, prefix, site = routers[key]
        root = parent + prefix
        if DYNAMIC in root and DYNAMIC not in parent:
            result.warnings.append(f"Dynamic prefix at {via[-1]['path'] if via else site['path']} ({key})")
        if prefix:
            via = [*via, site]
        for handler in handlers[key]:
            if DYNAMIC not in handler["route"]:
                result.routes.append({**handler, "route": root + handler["route"], "via": via,
                                      "dynamic": DYNAMIC in root})
                if len(result.routes) >= 10000:
                    result.warnings.append("Route limit reached.")
                    return result
            else:
                result.warnings.append(f"Dynamic route in {handler['path']}:{handler['line']}")
        for child, part, mount in mounts[key]:
            stack.append((child, root + part, (*ancestors, key), [*via, mount]))
    if stack:
        result.warnings.append("Router expansion limit reached.")
    return result


def matches(route, path):
    """Only match whole path segments. Treat an unknown value as one parameter."""
    expected = route.split("/")
    actual = path.split("/")
    if len(expected) != len(actual):
        return False
    for template, value in zip(expected, actual):
        parameter = re.fullmatch(r"\{\w+(?::(\w+))?\}", template)
        if parameter:
            if not value:
                return False
            if parameter[1] == "int" and value != DYNAMIC and not value.isdigit():
                return False
            if parameter[1] not in {None, "str", "int"}:
                return False
        elif template != value:
            return False
    return True


def connect(services):
    """An explicit host mapping is required; path similarity alone cannot identify a service."""
    hosts = defaultdict(list)
    by_method = defaultdict(list)
    for index, (host, analysis) in enumerate(services):
        hosts[host.lower()].append(index)
        for route in analysis.routes:
            if not route["dynamic"]:
                by_method[index, route["method"]].append(route)
    edges, unresolved = [], []
    for source, (_, analysis) in enumerate(services):
        for call in analysis.calls:
            try:
                # Use a URL-safe token so the question mark does not start a query.
                url = urlsplit(call["url"].replace(DYNAMIC, "{dynamic}"))
                host = url.hostname if url.scheme in {"http", "https"} else None
                port = url.port or (443 if url.scheme == "https" else 80)
                if host and f"{host}:{port}" in hosts:
                    host = f"{host}:{port}"
                path = url.path.replace("{dynamic}", DYNAMIC)
            except ValueError:
                host = None
            targets = hosts.get(host, [])
            reason = "Unknown or dynamic host"
            if len(targets) > 1:
                reason = "Several repositories use this host"
            elif len(targets) == 1:
                target = targets[0]
                candidates = [r for r in by_method[target, call["method"]] if matches(r["route"], path)]
                if len(candidates) == 1:
                    edges.append(dict(source=source, target=target, call=call, handler=candidates[0],
                                      host=host))
                    continue
                reason = "Multiple matching routes" if candidates else "No matching FastAPI method and path"
            unresolved.append(dict(source=source, call=call, reason=reason))
    return edges, unresolved
