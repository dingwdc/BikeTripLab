"""Train behaviour clusters without using anomaly scores or review labels."""

import warnings

import numpy as np
from sklearn.cluster import MiniBatchKMeans
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler


def phase(df):
    hour = df.hour.to_numpy(dtype=float) + df.start.dt.minute.to_numpy() / 60
    angle = hour * np.pi / 12
    return np.sin(angle), np.cos(angle)


def pattern_features(df):
    return np.column_stack(
        (
            np.log1p(df.seconds),
            np.log1p(df.meters),
            *phase(df),
            (df.weekday >= 5).astype(float),
            df.same.astype(float),
        )
    )


def _name(part, global_median):
    if len(part) == 0:
        return "未出现的模式"
    period = (
        "周末"
        if (part.weekday >= 5).mean() >= 0.6
        else "周中"
        if (part.weekday < 5).mean() >= 0.8
        else ""
    )
    peaks = np.bincount(part.hour, minlength=24).reshape(6, 4).sum(axis=1)
    block = ["凌晨", "清晨", "上午", "午后", "傍晚", "晚间"][int(peaks.argmax())]
    if part.same.mean() > 0.65:
        return (
            "短时"
            if part.seconds.median() < 180
            else "长时"
            if part.seconds.median() > 1200
            else period
        ) + "同站借还"
    dist = (
        "短程"
        if part.meters.median() < 0.8 * global_median
        else "长程"
        if part.meters.median() > 1.35 * global_median
        else "中程"
    )
    return period + block + dist


def fit_patterns(train, validation, test, seed, ks=range(3, 9), sample=1800):
    scaler = StandardScaler()
    x = scaler.fit_transform(pattern_features(train))
    val = scaler.transform(pattern_features(validation))
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(val), size=min(sample, len(val)), replace=False)
    candidates = []
    models = {}
    for k in ks:
        if not 2 <= k <= len(train):
            continue
        labels = []
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ConvergenceWarning)
            for offset in range(3):
                model = MiniBatchKMeans(
                    n_clusters=k,
                    n_init=3,
                    batch_size=min(len(train), 2048),
                    max_iter=75,
                    random_state=seed + offset,
                )
                model.fit(x)
                labels.append(model.predict(val))
                if offset == 0:
                    models[k] = model
        n_unique = len(np.unique(labels[0][idx]))
        sil = float(silhouette_score(val[idx], labels[0][idx])) if 2 <= n_unique < len(idx) else -1.0
        ari = float(
            np.mean([adjusted_rand_score(labels[i], labels[j]) for i, j in [(0, 1), (1, 2), (0, 2)]])
        )
        smallest = float(np.bincount(labels[0], minlength=k).min() / len(val))
        # Penalise degenerate/tiny modes. Use the same rule before viewing the test month.
        merit = sil + 0.15 * ari - (0.25 if smallest < 0.01 else 0)
        candidates.append(dict(k=int(k), silhouette=sil, ari=ari, smallest=smallest, merit=merit))
    if not candidates:
        raise ValueError("训练数据不足以聚类。")
    best = max(candidates, key=lambda item: (item["merit"], -item["k"]))
    if best["silhouette"] == -1:
        return (
            np.zeros(len(test), dtype=int),
            ["无可分模式"],
            dict(k=1, grid=candidates, sample=len(idx)),
        )
    model = models[best["k"]]
    train_y = model.predict(x)
    test_y = model.predict(scaler.transform(pattern_features(test)))
    baseline = train.meters.median()
    titles = []
    for k in range(model.n_clusters):
        title = _name(train.loc[train_y == k], baseline)
        if title in titles:
            title += f" {k + 1}"
        titles.append(title)
    return test_y, titles, dict(k=int(model.n_clusters), grid=candidates, sample=len(idx))


def summarize_patterns(df, labels, names, picked):
    out = []
    for k, name in enumerate(names):
        idx = labels == k
        if not idx.any():
            continue
        part = df.iloc[np.flatnonzero(idx)]
        count = int(picked[idx].sum())
        hist = np.bincount(part.hour, minlength=24)
        out.append(
            dict(
                id=k,
                name=name,
                n=int(idx.sum()),
                picks=count,
                per1000=1000 * count / len(part),
                peak=int(hist.argmax()),
                hours=hist.tolist(),
                same=float(part.same.mean()),
                weekend=float((part.weekday >= 5).mean()),
                seconds=float(part.seconds.median()),
                meters=float(part.meters.median()),
                speed=float(part.speed.median()),
            )
        )
    return sorted(out, key=lambda r: -r["n"])
