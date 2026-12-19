"""Question and retrieval features shared by the study and prediction endpoint."""
from math import exp
from statistics import mean

from src.retrieval.common import tokenize

DEPTH = 5
STOP = frozenset("a an the this that and or as it if is are was were has have had will would should "
                 "be been by why how where which who what when for from in into of on at to does do did "
                 "with its there can could may before after without while through during under using".split())


def terms(text):
    return {t for t in tokenize(text) if t not in STOP and len(t) > 1}


def features(question, dense, lexical):
    """No answers, labels, repository names, gold spans or question IDs enter the model."""
    query = terms(question)
    result = {}
    for name, hits in (("dense", dense), ("bm25", lexical)):
        scores = [h.score for h in hits] + [0.0] * (DEPTH - len(hits))
        tokens = [terms(h.chunk.search_text) for h in hits]
        symbols = set().union(*(terms(h.chunk.symbol or "") for h in hits))
        denom = max(1, len(query))
        result.update({
            name + "_top": scores[0],
            name + "_gap": scores[0] - scores[1],
            name + "_mean": mean(scores),
            name + "_best_overlap": max((len(query & t) / denom for t in tokens), default=0.0),
            name + "_coverage": len(query & set().union(*tokens)) / denom,
            name + "_symbol_overlap": len(query & symbols) / denom,
            name + "_files": len({h.chunk.path for h in hits}),
        })
    result["common_chunks"] = len({h.chunk.id for h in dense} & {h.chunk.id for h in lexical})
    result["common_files"] = len({h.chunk.path for h in dense} & {h.chunk.path for h in lexical})
    return result


def retrieve(index, question):
    dense = index.methods["dense"].search(question, DEPTH)
    lexical = index.methods["bm25"].search(question, DEPTH)
    return features(question, dense, lexical), dense


def predict(bundle, values):
    """Evaluate exported standardized logistic models. Scores are uncalibrated."""
    result = {}
    for name, model in bundle["models"].items():
        z = model["intercept"] + sum(
            coef * (values[key] - mu) / scale
            for key, coef, mu, scale in zip(bundle["features"], model["coef"], model["mean"],
                                            model["scale"], strict=True)
        )
        score = 1 / (1 + exp(-z)) if z >= 0 else exp(z) / (1 + exp(z))
        result[name] = {"score": score, "positive": bool(score >= model["cutoff"])}
    return result
