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
  "validator_version": "1.1.0",
  "thresholds": {
    "accept_threshold": 0.99,
    "reject_threshold": 0.6,
    "class_accept_thresholds": {"notumor": 0.999},
    "min_contrast_std": 20.0,
    "max_dark_pixel_ratio": 0.85,
    "min_sharpness": 10.0,
    "max_cam_area_ratio": 0.6,
    "cam_area_exempt_classes": ["notumor"],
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
Depuis la version 1.1.0 du validateur, le contrôle de zone Grad-CAM (`max_cam_area_ratio`) ne s'applique pas aux prédictions
`notumor` (`cam_area_exempt_classes`) : sans tumeur, une attention diffuse est normale. Décision prise sur le groupe validation
(`scripts/evaluate_pipeline.py`) : ce contrôle y envoyait en relecture 60 « notumor » bien classés et n'interceptait aucune erreur.
Le champ `thresholds` est recopié dans chaque résultat pour savoir, plus tard, avec quelles règles un cas a été jugé.

## 3. Résultat final (`final_result.json`, produit par l'orchestrateur)

Produit par `Orchestrator.run(case_id, png_bytes)` (`orchestrator/orchestrator.py`) et renvoyé par l'API (`POST /cases`, `GET /cases/{id}`).
Exemple réel (même gliome), journal abrégé :

```json
{
  "case_id": "CASE_001",
  "status": "REVIEW_REQUIRED",
  "status_label": "Révision requise",
  "predicted_class": "glioma",
  "confidence": 0.8289,
  "class_scores": {"glioma": 0.8289, "meningioma": 0.1173, "notumor": 0.0483, "pituitary": 0.0055},
  "model_id": "resnet18_brain_mri",
  "model_version": "1.0.0",
  "reasons": ["Confiance 0.8289 inférieure au seuil d'acceptation 0.99 pour « glioma » : relecture requise."],
  "stopped_at": null,
  "error": null,
  "integrity_before_validation": "INTEGRITY_VERIFIED",
  "explanation": {"method": "Grad-CAM", "target_class": "glioma", "cam_summary": {"...": "..."}, "disclaimer": "..."},
  "orchestrator_version": "1.0.0",
  "disclaimer": "Prototype pédagogique : ce résultat n'est pas un diagnostic médical.",
  "journal": [
    {"step": 1, "agent": "Orchestrator", "action": "start", "status": "OK", "detail": "Analyse du cas CASE_001 (orchestrateur 1.0.0)", "at": "2026-11-29T17:05:54.701Z", "duration_ms": null},
    {"step": 6, "agent": "InferenceAgent", "action": "predict", "status": "OK", "detail": "glioma (confiance 0.8289)", "at": "...", "duration_ms": 45},
    {"step": 13, "agent": "Orchestrator", "action": "decide", "status": "OK", "detail": "Décision finale : REVIEW_REQUIRED", "at": "...", "duration_ms": 154}
  ]
}
```

- `status` : `ACCEPTED` | `REVIEW_REQUIRED` | `REJECTED` | `ERROR` (erreur technique, par exemple panne du modèle).
- `stopped_at` : `null` si la chaîne est complète ; `"preprocessing"` (image invalide, `error.code` = code de `InvalidImageError`) ;
  `"inference"` (`error.code` = `INFERENCE_FAILED`).
- `integrity_before_validation` : résultat de `verify_case` sur les artefacts déjà enregistrés, juste avant la validation
  (`MODIFICATION_DETECTED` → la validation rejette le cas).
- `journal` : une ligne par action d'agent (`agent`, `action`, `status` ∈ `OK | STOPPED | ERROR`, `detail`, `at`, `duration_ms`).
  Il est dans ce fichier, donc **haché et ancré** sur la blockchain avec le résultat : le modifier donne `MODIFICATION_DETECTED`.
  Seule l'action « enregistrer FINAL_RESULT » n'y figure pas (elle a lieu après l'écriture du fichier).

## 4. Artefact enregistré sur Fabric (traceability/ → chaincode)

```json
{
  "artifact_id": "ART_CASE_001_prediction",
  "case_id": "CASE_001",
  "artifact_type": "PREDICTION",
  "sha256": "7381de1b25da...",
  "timestamp": "2026-11-29T17:05:56.112Z",
  "tx_id": "3f0c9a…(64 caractères hexadécimaux)",
  "model_version": "1.0.0",
  "parent_artifact_id": "ART_CASE_001_features",
  "storage_ref": "storage/cases/CASE_001/prediction.json"
}
```

- `timestamp` et `tx_id` sont posés par le chaincode (heure et identifiant de la transaction Fabric, identiques sur tous les pairs).
  L'heure est proposée par le client de la transaction : ce n'est pas une horloge certifiée.
- `artifact_type` : `ORIGINAL_IMAGE` | `PREPROCESSED_IMAGE` | `FEATURES` | `PREDICTION` | `VALIDATION` | `EXPLANATION` | `FINAL_RESULT`.

Chaîne de provenance (chaque artefact référence le précédent par `parent_artifact_id`) :

ORIGINAL_IMAGE → PREPROCESSED_IMAGE → FEATURES → PREDICTION → VALIDATION → EXPLANATION → FINAL_RESULT

- `FEATURES` (`features.json`) = le résumé du prétraitement (`summary` de `preprocess_file` : format et taille d'entrée,
  indicateurs de qualité, étapes appliquées, configuration). Décision prise : il fait partie de la chaîne.
- Arrêt précoce : `FINAL_RESULT` est relié directement au dernier artefact enregistré
  (image invalide : `ORIGINAL_IMAGE → FINAL_RESULT` ; panne du modèle : `… → FEATURES → FINAL_RESULT`).
- Grad-CAM est **calculé** avant la validation (elle contrôle sa cohérence) mais **enregistré** après, dans l'ordre de la chaîne du sujet.

## 5. Fonctions du chaincode

| Fonction | Rôle | Qui |
|---|---|---|
| `RegisterArtifact(json)` | Enregistre un artefact (jamais d'écrasement, parent obligatoire et du même cas) | Org1 seulement |
| `GetArtifact(artifact_id)` | Lit un artefact | tous |
| `GetCaseHistory(case_id)` | Tous les artefacts d'un cas, dans l'ordre de la chaîne | tous |
| `VerifyHash(artifact_id, sha256)` | Compare un hash à celui enregistré → `INTEGRITY_VERIFIED` / `MODIFICATION_DETECTED` | tous |

## 6. Organisation du stockage hors chaîne

```
storage/cases/CASE_001/
  original.png        image reçue, convertie en PNG (c'est ce fichier qui est haché, puis prétraité)
  preprocessed.png    image 224×224 donnée au modèle
  features.json       résumé du prétraitement
  prediction.json     sortie du modèle (section 1)
  validation.json     sortie de la validation (section 2)
  gradcam.png         carte Grad-CAM superposée à l'image prétraitée
  final_result.json   résultat final + journal des agents (section 3)
```

Jamais de nom de patient ni de nom de fichier d'origine. Un fichier n'est jamais écrasé.

## 7. Endpoints de l'API

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/` | Interface web (`frontend/index.html`) |
| POST | `/cases` | Upload (JPEG ou PNG, 10 Mo max) → `case_id` + lancement de l'orchestrateur |
| GET | `/cases/{id}` | Résultat du cas (`final_result.json`) |
| GET | `/cases/{id}/files/{nom}` | Un des 7 fichiers ci-dessus (liste fermée), pour l'affichage |
| GET | `/cases/{id}/history` | Historique blockchain |
| POST | `/cases/{id}/verify` | Vérifie l'intégrité de tous les fichiers du cas |
