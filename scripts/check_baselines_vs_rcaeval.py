"""Compare src/engine/baselines.py with RCAEval nsigma()/baro() (logic copied from RCAEval, sklearn scalers).

Usage: python scripts/check_baselines_vs_rcaeval.py   (needs scikit-learn and data/; runs on dev-30)
import json, sys
import pandas as pd
from sklearn.preprocessing import RobustScaler, StandardScaler
sys.path.insert(0, ".")
from src.engine.baselines import column_scores

def drop_time(df):
    return df.drop(columns=["time"]) if "time" in df else df
def drop_constant(df):
    return df.loc[:, (df != df.iloc[0]).any()]
def convert_mem_mb(df):
    def f(x):
        if not x.name.endswith("_mem"): return x
        return x / 1e6
    return df.apply(f)
def preprocess(data):
    return convert_mem_mb(drop_constant(drop_time(data)))
def rcaeval(data, inject_time, scaler):
    n = preprocess(data[data["time"] < inject_time]); a = preprocess(data[data["time"] >= inject_time])
    inter = [x for x in n.columns if x in a.columns]
    out = {}
    for col in inter:
        s = scaler().fit(n[col].to_numpy().reshape(-1, 1))
        out[col] = max(s.transform(a[col].to_numpy().reshape(-1, 1))[:, 0])
    return out

cases = [c["case_id"] for c in json.load(open("eval/cases_30.json"))]
worst, n_cols, rank_same = 0.0, 0, 0
n_nan = 0
bad = []
for cid in cases:
    m = pd.read_parquet(f"data/{cid}/metrics.parquet"); inj = int(open(f"data/{cid}/inject_time.txt").read())
    for robust, sc in ((False, StandardScaler), (True, RobustScaler)):
        ref, mine = rcaeval(m, inj, sc), column_scores(m, inj, robust)
        nan_lead = {k for k, v in ref.items() if v != v}
        n_nan += len(nan_lead & set(mine))
        ref = {k: v for k, v in ref.items() if v == v}
        assert set(ref) == set(mine) - nan_lead, (cid, set(ref) ^ (set(mine) - nan_lead))
        for k in ref:
            d = abs(ref[k] - mine[k]) / max(1.0, abs(ref[k])); n_cols += 1
            if d > 1e-6: bad.append((round(d, 3), cid, k, robust, ref[k], mine[k]))
            worst = max(worst, d)
        mine_cmp = {k: v for k, v in mine.items() if k in ref}
        rank_same += sorted(ref, key=ref.get, reverse=True)[:5] == sorted(mine_cmp, key=mine_cmp.get, reverse=True)[:5]
print(f"columns whose first anomalous sample is NaN (RCAEval builtin max -> NaN, ours nanmax): {n_nan}")
print(f"columns compared: {n_cols}, max relative score difference: {worst:.2e}, identical top-5 column order: {rank_same}/{2*len(cases)}")
print(len(bad)); [print(b) for b in sorted(bad, reverse=True)[:8]]
