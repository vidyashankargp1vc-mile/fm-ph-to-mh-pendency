#!/usr/bin/env python3
"""Build dashboard data: data/*.zip (or .csv) -> docs/data/<date>.json + docs/data/index.json.
Usage: python build.py
Delay (hours) = (dispatched_to_tc time, or snapshot if still undispatched) - Dispatch_Cut_Off.
"""
import glob, io, json, os, re, sys, zipfile
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "docs", "data")
CFG = json.load(open(os.path.join(ROOT, "config.json")))
MAXBIN = 47  # delays >= 47h share the last bin


def read_source(path):
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".csv") and not n.startswith("__MACOSX")]
            if not names:
                raise SystemExit(f"{path}: no csv inside")
            with z.open(names[0]) as f:
                return pd.read_csv(f, low_memory=False)
    return pd.read_csv(path, low_memory=False)


def file_date(path, df):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(path))
    return m.group(1) if m else str(df["origin_date"].iloc[0])


def process(path):
    df = read_source(path)
    raw = len(df)
    df = df.drop_duplicates("tracking_id")
    for c in ("Dispatch_Cut_Off", "mp_dispatched_to_tc_date_time"):
        df[c] = pd.to_datetime(df[c], errors="coerce")

    if CFG["snapshot"] == "auto":
        snap = df["mp_dispatched_to_tc_date_time"].max()
        if pd.isna(snap):
            for col in ("mt_last_updated_at", "mp_received_at_origin_date_time", "Dispatch_Cut_Off"):
                if col in df.columns:
                    val = pd.to_datetime(df[col], errors="coerce").max()
                    if pd.notna(val):
                        snap = val
                        break
        if pd.isna(snap):
            snap = pd.Timestamp.now()
    else:
        snap = pd.Timestamp(CFG["snapshot"])

    end = df["mp_dispatched_to_tc_date_time"].fillna(snap)
    df["dh"] = ((end - df["Dispatch_Cut_Off"]).dt.total_seconds() / 3600).clip(lower=0)
    df["bin"] = np.minimum(df["dh"].fillna(0).astype(int), MAXBIN)
    df["pend"] = df["TID_Not_Dispatched"].astype(int)
    df["lost"] = df["TID_Marked_Lost"].astype(int)
    df["sat"] = df["Satellite or not"].fillna("Unmapped")
    df["cut"] = df["Dispatch_Cut_Off"].dt.strftime("%d %b %H:%M")
    df["cutk"] = df["Dispatch_Cut_Off"].dt.strftime("%Y%m%d%H%M")
    df["mh"] = df["expected_mh_mdm_name"].fillna("Unmapped")
    df["grey"] = df["Is_Grey_Area"].fillna(False).astype(int) if "Is_Grey_Area" in df.columns else 0

    hubs = df.groupby("name").agg(z=("Zone", "first"), g=("GM", "first"), s=("sat", "first")).reset_index()
    hubs = hubs.sort_values("name").reset_index(drop=True)
    hidx = {n: i for i, n in enumerate(hubs["name"])}

    def dim(col):
        vals = sorted(df[col].dropna().unique().tolist(), key=str)
        return vals, {v: i for i, v in enumerate(vals)}

    stv, sti = dim("mp_current_status")
    ztv, zti = dim("zonetype")
    mhv, mhi = dim("mh")
    cuts = df.drop_duplicates("cutk").sort_values("cutk")["cut"].tolist()
    ci = {v: i for i, v in enumerate(cuts)}

    g = df.groupby(["name", "mp_current_status", "zonetype", "mh", "cut", "pend", "lost", "bin", "grey"], dropna=False).agg(
        n=("tracking_id", "size"), l=("lost", "sum"), d=("dh", "sum")).reset_index()
    rows = {
        "h": [hidx[x] for x in g["name"]], "st": [sti[x] for x in g["mp_current_status"]],
        "zt": [zti.get(x, -1) for x in g["zonetype"]], "mh": [mhi[x] for x in g["mh"]],
        "c": [ci[x] for x in g["cut"]], "p": g["pend"].tolist(), "b": g["bin"].tolist(),
        "n": g["n"].tolist(), "l": g["l"].tolist(), "d": [round(x, 2) for x in g["d"]],
        "grey": g["grey"].tolist(),
    }

    df_view = df[df["grey"] == 0]
    s = df_view.groupby(["seller_id", "name"]).agg(n=("tracking_id", "size"), p=("pend", "sum"), d=("dh", "mean")).reset_index()
    s = s.sort_values("n", ascending=False).head(40)
    sellers = [[r.seller_id, hidx[r.name], int(r.n), int(r.p), round(r.d, 1)] for r in s.itertuples()]

    sid = {v: i for i, v in enumerate(sorted(df["seller_id"].dropna().unique().tolist()))}
    dtm = ((df["mp_dispatched_to_tc_date_time"] - pd.Timestamp("1970-01-01")) // pd.Timedelta("1min")).fillna(0).astype(int)
    raw_cols = {
        "t": df["tracking_id"].tolist(), "h": [hidx[x] for x in df["name"]],
        "st": [sti[x] for x in df["mp_current_status"]], "zt": [zti.get(x, -1) for x in df["zonetype"]],
        "mh": [mhi[x] for x in df["mh"]], "c": [ci[x] for x in df["cut"]],
        "s": [sid.get(x, -1) for x in df["seller_id"]], "p": df["pend"].tolist(), "l": df["lost"].tolist(),
        "d": [round(x, 1) for x in df["dh"]], "dt": dtm.tolist(), "sellers": list(sid),
        "grey": df["grey"].tolist(),
    }

    tot = len(df_view)
    grey_tot = int(df["grey"].sum())
    summary = {
        "date": file_date(path, df),
        "total": tot,
        "grey": grey_tot,
        "pending": int(df_view.pend.sum()),
        "late": int(tot - df_view.pend.sum()),
        "lost": int(df_view.lost.sum()),
        "avg": round(float(df_view.dh.mean()), 2) if tot else 0.0,
    }
    data = {
        "meta": {"date": summary["date"], "snapshot": snap.strftime("%Y-%m-%d %H:%M") if pd.notna(snap) else "",
                 "rows_raw": raw, "rows": len(df), "rows_excl_grey": tot, "grey": grey_tot,
                 "dupes_removed": raw - len(df), "edges": CFG["bucket_edges_hours"],
                 "title": CFG["title"], "top_hubs": CFG["top_hubs"], "source": os.path.basename(path)},
        "hubs": hubs.to_dict("list"), "status": stv, "zonetype": ztv, "mh": mhv, "cuts": cuts,
        "rows": rows, "sellers": sellers,
    }
    return summary, data, raw_cols


def main():
    os.makedirs(OUT, exist_ok=True)
    for f in glob.glob(os.path.join(OUT, "*.json")):
        os.remove(f)
    srcs = sorted(glob.glob(os.path.join(ROOT, "data", "*.zip")) + glob.glob(os.path.join(ROOT, "data", "*.csv")))
    if not srcs:
        sys.exit("no data/*.zip found")
    index = {}
    for p in srcs:
        summ, data, raw = process(p)
        index[summ["date"]] = summ  # later file with same date wins
        json.dump(data, open(os.path.join(OUT, summ["date"] + ".json"), "w"), separators=(",", ":"))
        json.dump(raw, open(os.path.join(OUT, summ["date"] + ".raw.json"), "w"), separators=(",", ":"))
        print(f"{os.path.basename(p)} -> {summ['date']}.json  {summ['total']} excl. grey ({summ['grey']} grey)")
    dates = sorted(index)
    json.dump({"dates": dates, "latest": dates[-1], "summary": [index[d] for d in dates]},
              open(os.path.join(OUT, "index.json"), "w"), separators=(",", ":"))


if __name__ == "__main__":
    main()
