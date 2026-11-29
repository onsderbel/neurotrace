# Contrat de données entre modules

Ce document est la référence commune. Toute modification se discute à deux.

## 1. Sortie du module IA (ai/ -> backend/)

Produite par `NeuroTraceModel.predict(tensor, case_id)` (`ai/inference.py`). Exemple réel (gliome) :

```json
{
  "case_id": "CASE_001",
  "predicted_class": "glioma",
  "class_scores": {"glioma": 0.8289, "meningioma": 0.1173, "notumor": 0.0483, "pituitary": 0.0055},
  "confidence": 0.8289,
  "model_id": "resnet18_brain_mri",
  "model_version": "1.0.0"
}
```

- Classes : `glioma`, `meningioma`, `notumor`, `pituitary`.
- `confidence` = score de la classe prédite ; la somme des scores vaut 1 (à 0,01 près).

### 1 bis. Sortie de l'explication (Grad-CAM)

Produite par `NeuroTraceModel.explain(...)`, qui renvoie la carte de chaleur (enregistrée en `gradcam.png`) et ce résumé :

```json
{
  "method": "Grad-CAM",
  "target_layer": "layer4[-1]",
  "target_class": "glioma",
  "model_id": "resnet18_brain_mri",
  "model_version": "1.0.0",
  "cam_summary": {
    "empty": false,
    "peak_xy": [0.502, 0.215],
    "center_of_mass_xy": [0.537, 0.263],
    "high_activation_area_ratio": 0.1868
  },
  "disclaimer": "Aide à l'interprétation uniquement : les zones mises en évidence indiquent où le modèle a regardé, pas la présence prouvée d'une tumeur."
}
```

Les coordonnées sont relatives (entre 0 et 1) à l'image 224×224.

## 2. Sortie du module de validation

Produite par `validate(prediction, preprocess_summary, explanation, previous_steps_verified=...)` (`ai/validation.py`).
Ne lève jamais d'exception : une erreur interne donne `REJECTED`. Exemple réel (même gliome) :

```json
{
  "case_id": "CASE_001",
  "status": "REVIEW_REQUIRED",
  "reasons": ["Confiance 0.8289 inférieure au seuil d'acceptation 0.99 pour « glioma » : relecture requise."],
  "checks": [
    {"name": "prediction_coherence", "result": "PASS", "detail": "Sortie de l'IA cohérente (scores, classe prédite et confiance concordent)."},
    {"name": "model_identity", "result": "SKIPPED", "detail": "Aucun modèle attendu n'est configuré."},
    {"name": "confidence", "result": "REVIEW", "detail": "Confiance 0.8289 inférieure au seuil d'acceptation 0.99 pour « glioma » : relecture requise."},
    {"name": "preprocessing_status", "result": "PASS", "detail": "Prétraitement terminé correctement."},
    {"name": "image_quality", "result": "PASS", "detail": "Indicateurs de qualité d'image dans les limites attendues."},
    {"name": "explanation_consistency", "result": "PASS", "detail": "Explication cohérente avec la prédiction."},
    {"name": "previous_steps_integrity", "result": "SKIPPED", "detail": "Intégrité des étapes précédentes non vérifiée."}
  ],
  "model_id": "resnet18_brain_mri",
  "model_version": "1.0.0",
  "validator_version": "1.0.0",
  "thresholds": {
    "accept_threshold": 0.99,
    "reject_threshold": 0.6,
    "class_accept_thresholds": {"notumor": 0.999},
    "min_contrast_std": 20.0,
    "max_dark_pixel_ratio": 0.85,
    "min_sharpness": 10.0,
    "max_cam_area_ratio": 0.6,
    "score_sum_tolerance": 0.01,
    "expected_model_id": null,
    "expected_model_version": null
  }
}
```

`status` : `ACCEPTED` | `REVIEW_REQUIRED` | `REJECTED`. Chaque contrôle (`checks`) vaut `PASS`, `REVIEW`, `FAIL` ou `SKIPPED` :
un seul `FAIL` donne `REJECTED`, sinon un seul `REVIEW` donne `REVIEW_REQUIRED`, sinon `ACCEPTED`.
`reasons` reprend les contrôles `FAIL`/`REVIEW` (ou, si tout est accepté, les contrôles `PASS`).

Seuils de confiance (choisis sur le groupe validation, avec `ai/results/predictions.csv`) :

| Confiance | Résultat |
|---|---|
| ≥ 0,99 (≥ 0,999 si la classe prédite est `notumor`) | accepté |
| de 0,60 à ces seuils | révision requise |
| < 0,60 | rejeté |

Le seuil plus strict pour `notumor` vient du fait qu'un faux « pas de tumeur » est plus grave qu'un faux « tumeur ».
Les seuils de qualité d'image et de zone Grad-CAM (`min_contrast_std`, `max_dark_pixel_ratio`, `min_sharpness`, `max_cam_area_ratio`)
sont **provisoires** : ils ne déclenchent qu'une relecture, jamais un rejet.
Le champ `thresholds` est recopié dans chaque résultat pour savoir, plus tard, avec quelles règles un cas a été jugé.

## 3. Artefact enregistré sur Fabric (backend/ -> chaincode)

```json
{
  "artifact_id": "ART_CASE_001_prediction",
  "case_id": "CASE_001",
  "artifact_type": "PREDICTION",
  "sha256": "e3b0c44298fc1c149afbf4c8996fb924...",
  "timestamp": "2026-11-21T14:30:00Z",
  "model_version": "1.0.0",
  "parent_artifact_id": "ART_CASE_001_preprocessed",
  "storage_ref": "storage/cases/CASE_001/prediction.json"
}
```

`artifact_type` : `ORIGINAL_IMAGE` | `PREPROCESSED_IMAGE` | `PREDICTION` | `VALIDATION` | `EXPLANATION` | `FINAL_RESULT`

Chaîne de provenance :
ORIGINAL_IMAGE -> PREPROCESSED_IMAGE -> PREDICTION -> VALIDATION -> EXPLANATION -> FINAL_RESULT

> **Point ouvert (à décider à deux)** : le chaincode accepte aussi le type `FEATURES`, mais il n'est pas dans la chaîne
> de l'`ArtifactRecorder`. Soit on crée un `features.json` (résumé du prétraitement : opérations, paramètres, indicateurs
> de qualité) enregistré comme artefact `FEATURES`, soit ce résumé va dans `final_result.json`.

## 4. Fonctions du chaincode

| Fonction | Rôle |
|---|---|
| `RegisterArtifact(json)` | Enregistre un artefact |
| `GetArtifact(artifact_id)` | Lit un artefact |
| `GetCaseHistory(case_id)` | Tous les artefacts d'un cas |
| `VerifyHash(artifact_id, sha256)` | Compare un hash à celui enregistré |

## 5. Organisation du stockage hors chaîne

```
storage/cases/CASE_001/
  original.png
  preprocessed.png
  prediction.json
  validation.json
  gradcam.png
  final_result.json
```

## 6. Endpoints API (proposition)

| Méthode | Route | Rôle |
|---|---|---|
| POST | `/cases` | Upload + lance le pipeline |
| GET | `/cases/{id}` | Résultat du cas |
| GET | `/cases/{id}/history` | Historique blockchain |
| POST | `/cases/{id}/verify` | Vérifie l'intégrité |
