#!/usr/bin/env python3
"""Évaluation du pipeline COMPLET (prétraitement → IA → Grad-CAM → validation) sur le dataset.

Pourquoi ce script ? Les statistiques de ai/results/predictions.csv (Colab) ne tiennent compte que de
la confiance. Le vrai système applique aussi les contrôles de qualité d'image et de Grad-CAM : ce script
mesure ce que le système fait réellement, image par image, avec le même code que l'API.

Les images évaluées sont exactement celles de predictions.csv : groupe « validation » (840 images,
tirées du dossier Training, sert à CHOISIR les règles) et groupe « test » (1600 images jamais vues,
sert seulement à MESURER).

Usage :
    python scripts/evaluate_pipeline.py --dataset /chemin/vers/archive_decompressee
Sortie : ai/results/pipeline_evaluation.csv (une ligne par image) et un résumé à l'écran.
La blockchain n'intervient pas ici (on mesure les décisions, pas l'intégrité).
"""
import argparse
import csv
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai.inference import load_model                      # noqa: E402
from ai.preprocessing import InvalidImageError, preprocess_file   # noqa: E402
from ai.validation import ValidationConfig, validate      # noqa: E402

FIELDS = ["split", "file", "true_class", "pred_class", "confidence", "colab_confidence", "status",
          "review_or_fail_checks", "cam_area_ratio", "correct"]


def evaluate(dataset: Path, out: Path, config: ValidationConfig | None = None):
    model = load_model(ROOT / "ai" / "models" / "neurotrace_model.pt")
    cfg_pre = model.preprocess_config()
    rows_in = list(csv.DictReader(open(ROOT / "ai" / "results" / "predictions.csv", encoding="utf-8")))
    rows_out, t0 = [], time.time()
    for i, r in enumerate(rows_in, 1):
        path = dataset / r["file"]
        try:
            pre = preprocess_file(path, cfg_pre)
        except InvalidImageError as e:
            rows_out.append({"split": r["split"], "file": r["file"], "true_class": r["true_class"],
                             "status": "REJECTED", "review_or_fail_checks": f"preprocessing:{e.code}"})
            continue
        pred = model.predict(pre.tensor)
        _, expl = model.explain(pre.tensor, prediction=pred)
        val = validate(pred, pre.summary, expl, config)
        flagged = [c["name"] for c in val["checks"] if c["result"] in ("REVIEW", "FAIL")]
        rows_out.append({
            "split": r["split"], "file": r["file"], "true_class": r["true_class"],
            "pred_class": pred["predicted_class"], "confidence": pred["confidence"],
            "colab_confidence": round(float(r["confidence"]), 4), "status": val["status"],
            "review_or_fail_checks": "|".join(flagged),
            "cam_area_ratio": expl["cam_summary"]["high_activation_area_ratio"],
            "correct": int(pred["predicted_class"] == r["true_class"]),
        })
        if i % 200 == 0:
            print(f"  {i}/{len(rows_in)} images ({time.time() - t0:.0f} s)", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows_out)
    return rows_out


def summarize(rows, split):
    rows = [r for r in rows if r["split"] == split]
    n = len(rows)
    st = Counter(r["status"] for r in rows)
    acc = [r for r in rows if r["status"] == "ACCEPTED"]
    acc_err = [r for r in acc if not r.get("correct")]
    errors = [r for r in rows if r.get("correct") == 0]
    caught = [r for r in errors if r["status"] != "ACCEPTED"]
    print(f"\n=== {split} ({n} images) ===")
    for s in ("ACCEPTED", "REVIEW_REQUIRED", "REJECTED"):
        print(f"  {s:<16} {st[s]:>5}  ({st[s] / n:.1%})")
    if acc:
        print(f"  précision des cas acceptés : {1 - len(acc_err) / len(acc):.2%} ({len(acc_err)} erreurs acceptées)")
    if errors:
        print(f"  erreurs du modèle : {len(errors)}, interceptées (révision ou rejet) : {len(caught)} ({len(caught) / len(errors):.0%})")
    print("  par classe réelle (acceptés / révision / rejetés) :")
    by = defaultdict(Counter)
    for r in rows:
        by[r["true_class"]][r["status"]] += 1
    for c in sorted(by):
        b = by[c]
        print(f"    {c:<11} {b['ACCEPTED']:>4} / {b['REVIEW_REQUIRED']:>4} / {b['REJECTED']:>4}")
    print("  contrôles déclencheurs (révision ou rejet) :")
    trig = Counter(name for r in rows for name in (r["review_or_fail_checks"] or "").split("|") if name)
    for name, k in trig.most_common():
        print(f"    {name:<26} {k:>5}")
    # Le modèle donne-t-il ici les mêmes confiances que dans Colab ? (reproductibilité)
    diffs = [abs(r["confidence"] - r["colab_confidence"]) for r in rows if r.get("confidence") is not None]
    if diffs:
        print(f"  écart max de confiance avec Colab : {max(diffs):.4f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True, help="dossier contenant Training/ et Testing/")
    ap.add_argument("--out", default=str(ROOT / "ai" / "results" / "pipeline_evaluation.csv"))
    args = ap.parse_args()
    rows = evaluate(Path(args.dataset), Path(args.out))
    for split in ("validation", "test"):
        summarize(rows, split)
    print(f"\nDétail image par image : {args.out}")
