"""Small, source-linked GitHub Actions outlines, without running workflow code."""
from pathlib import PurePosixPath

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from src.models import Snapshot


class OutlineLoader(yaml.BaseLoader):
    """Only compose YAML nodes. Reject aliases to bound graph traversal."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("Alias in workflow")
        return super().compose_node(parent, index)


def fields(node):
    if not isinstance(node, MappingNode):
        return {}
    values = {}
    for key, value in node.value:
        if not isinstance(key, ScalarNode) or key.value in values:
            raise ValueError("Invalid mapping")
        values[key.value] = value
    return values


def scalar(node, default=""):
    return node.value[:150] if isinstance(node, ScalarNode) else default


def labels(node):
    return [scalar(n) for n in node.value[:8]] if isinstance(node, SequenceNode) else [scalar(node)]


def workflow_outline(path, text):
    result = dict(path=path, name=PurePosixPath(path).stem, events=[], jobs=[], line=1, partial=True)
    try:
        root = yaml.compose(text, Loader=OutlineLoader)
        values = fields(root)
        trigger = values.get("on")
        if not trigger or not fields(values.get("jobs")):
            return result
        result["name"] = scalar(values.get("name")) or result["name"]
        result["line"] = next(k.start_mark.line + 1 for k, _ in root.value if k.value == "on")
        events = []
        if isinstance(trigger, MappingNode):
            for key, event in trigger.value[:12]:
                if not scalar(key):
                    raise ValueError("Unsupported event")
                filters = fields(event)
                restrictions = []
                for name in ("branches", "branches-ignore", "tags", "tags-ignore", "paths", "paths-ignore"):
                    if name in filters:
                        restrictions.append(name + " " + ", ".join(labels(filters[name])))
                events.append(dict(name=scalar(key), filters=restrictions, line=key.start_mark.line + 1))
        else:
            events = [dict(name=name, filters=[], line=result["line"]) for name in labels(trigger) if name]
        jobs = []
        for key, job in values["jobs"].value[:24]:
            spec = fields(job)
            steps = spec.get("steps")
            outline = []
            if isinstance(steps, SequenceNode):
                for step in steps.value[:40]:
                    parts = fields(step)
                    label = scalar(parts.get("name")) or scalar(parts.get("uses")) or "Run step"
                    outline.append(dict(name=label, line=step.start_mark.line + 1))
            jobs.append(dict(name=scalar(spec.get("name")) or scalar(key), line=key.start_mark.line + 1,
                             steps=outline))
        result.update(events=events, jobs=jobs, partial=not bool(events))
    except (yaml.YAMLError, ValueError, RecursionError):
        pass  # The file remains readable even when an outline is unavailable.
    return result


def workflows(snapshot: Snapshot):
    return [workflow_outline(f.path, f.text) for f in snapshot.files
            if f.path.startswith(".github/workflows/") and f.path.lower().endswith((".yml", ".yaml"))]
