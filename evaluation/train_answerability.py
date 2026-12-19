"""Nested leave-one-repository-out evaluation and full-data logistic model export."""
import hashlib
import json

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from evaluation.answerability_features import OUT, datasets
from evaluation.data import write_json
from src.retrieval.answerability import DEPTH, features, predict

TARGETS = ("answerable", "covered")
GRIDS = {"logistic": (0.1, 1.0, 10.0), "forest": (2, 5)}
COLUMNS = list(features("", [], []))


def inputs():
    info = json.loads((OUT / "manifest.json").read_text())
    path = OUT / "features.csv"
    if (hashlib.sha256(path.read_bytes()).hexdigest() != info["table_sha256"]
            or info["features"] != COLUMNS or info["depth"] != DEPTH):
        raise ValueError("Rebuild the feature table with evaluation.answerability_features")
    frame = pd.read_csv(path)
    questions = []
    for name, data, digest in datasets():
        if info["repositories"][name]["sha256"] != digest:
            raise ValueError(f"Rebuild features after editing {name}")
        questions.extend((name, q["id"], int(q["answerable"]), q["question"]) for q in data["questions"])
    labels = pd.DataFrame(questions, columns=["repo", "id", "answerable", "question"])
    if (not labels.iloc[:, :3].equals(frame.iloc[:, :3])
            or not frame.covered.isin([0, 1]).all() or (frame.covered > frame.answerable).any()
            or not np.isfinite(frame[COLUMNS].to_numpy()).all()):
        raise ValueError("Invalid labels or features")
    return frame.assign(question=labels.question), info


def estimator(name, param):
    if name == "forest":
        return RandomForestClassifier(n_estimators=100, min_samples_leaf=param,
                                      class_weight="balanced", random_state=42)
    return make_pipeline(StandardScaler(), LogisticRegression(C=param, class_weight="balanced", max_iter=1500))


def tune(name, x, y, groups):
    """Select regularization or leaf size on whole validation repos inside the training split."""
    def score(param):
        values = []
        for fit, val in LeaveOneGroupOut().split(x, y, groups):
            model = estimator(name, param).fit(x[fit], y[fit])
            values.append(balanced_accuracy_score(y[val], model.predict(x[val])))
        return np.mean(values)

    best = max(GRIDS[name], key=score)
    return estimator(name, best).fit(x, y), best


def threshold(scores, y, groups):
    """Fit a one-feature decision rule on training projects, weighting each project equally."""
    unique = np.unique(scores)
    cuts = np.r_[unique[0], (unique[1:] + unique[:-1]) / 2, np.nextafter(unique[-1], np.inf)]
    above = scores[:, None] >= cuts
    per_group = []
    for repo in np.unique(groups):
        mask = groups == repo
        tpr = above[mask & (y == 1)].mean(axis=0)
        tnr = 1 - above[mask & (y == 0)].mean(axis=0)
        per_group.append((tpr + tnr) / 2)
    return float(cuts[np.mean(per_group, axis=0).argmax()])


def evaluate(frame, target):
    x = frame[COLUMNS].to_numpy()
    y, groups = frame[target].to_numpy(), frame.repo.to_numpy()
    rows = []
    for train, test in LeaveOneGroupOut().split(x, y, groups):
        assert set(groups[train]).isdisjoint(groups[test])
        held = groups[test[0]]

        def save(name, scores, cutoff=0.5, param=None):
            for i, score in zip(test, scores, strict=True):
                rows.append(dict(target=target, repo=held, id=frame.id.iloc[i], model=name, actual=y[i],
                                 predicted=int(score >= cutoff), score=score, cutoff=cutoff, parameter=param))

        save("always_yes", np.ones(len(test)))
        for col in ("dense_top", "bm25_top"):
            values = frame[col].to_numpy()
            save(col, values[test], threshold(values[train], y[train], groups[train]))
        for name in ("question_only", "question_and_search"):
            columns = [("words", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True), "question")]
            if name == "question_and_search":
                columns.append(("search", StandardScaler(), COLUMNS))
            text = make_pipeline(ColumnTransformer(columns),
                                 LogisticRegression(class_weight="balanced", max_iter=1500))
            text.fit(frame.iloc[train], y[train])
            save(name, text.predict_proba(frame.iloc[test])[:, 1])
        for name in GRIDS:
            model, param = tune(name, x[train], y[train], groups[train])
            save(name, model.predict_proba(x[test])[:, 1], param=param)
    return rows


def metrics(group):
    y, p = group.actual, group.predicted
    tn, fp, fn, tp = confusion_matrix(y, p, labels=[0, 1]).ravel()
    return dict(n=len(y), tp=tp, tn=tn, fp=fp, fn=fn, accuracy=(tp+tn)/len(y),
                balanced_accuracy=balanced_accuracy_score(y, p), macro_f1=f1_score(y, p, average="macro"),
                precision=tp/max(tp+fp, 1), recall=tp/(tp+fn), specificity=tn/(tn+fp))


def summarize(predictions, keys):
    return pd.DataFrame([dict(zip(keys, values), **metrics(group))
                         for values, group in predictions.groupby(keys, sort=False)])


def export(frame, info):
    # Refit for inference only. These scores never enter the benchmark tables.
    bundle = {k: info[k] for k in ("chunk_size", "overlap", "embedding_model", "embedding_revision",
                                    "depth", "features", "table_sha256")}
    bundle["models"] = {}
    x = frame[COLUMNS].to_numpy()
    for target in TARGETS:
        (scaler, lr), c = tune("logistic", x, frame[target].to_numpy(), frame.repo.to_numpy())
        bundle["models"][target] = dict(C=c, cutoff=0.5, mean=scaler.mean_.tolist(), scale=scaler.scale_.tolist(),
                                       coef=lr.coef_[0].tolist(), intercept=float(lr.intercept_[0]))
        expected = lr.predict_proba(scaler.transform(x))[:, 1]
        actual = [predict(bundle, dict(zip(COLUMNS, row)))[target]["score"] for row in x]
        np.testing.assert_allclose(actual, expected, atol=1e-12, rtol=0)
    write_json(OUT / "classifier.json", bundle)


def main():
    frame, info = inputs()
    predictions = pd.DataFrame([row for target in TARGETS for row in evaluate(frame, target)])
    by_repo = summarize(predictions, ["target", "model", "repo"])
    summary = summarize(predictions, ["target", "model"])
    mean_ba = by_repo.groupby(["target", "model"]).balanced_accuracy.mean().rename("mean_repo_ba")
    summary = summary.join(mean_ba, on=["target", "model"])
    predictions.to_csv(OUT / "predictions.csv", index=False)
    by_repo.to_csv(OUT / "by_repo.csv", index=False, float_format="%.6f")
    summary.to_csv(OUT / "summary.csv", index=False, float_format="%.6f")
    export(frame, info)
    print(summary.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
