# Scénario de démonstration NeuroTrace

Durée visée : **10 à 12 minutes**. Chaque analyse prend **environ 15 secondes** sur le vrai Fabric
(7 enregistrements, chacun attend la validation de son bloc) : c'est normal, on le dit au jury.

Fil conducteur à garder en tête : **l'IA joue le médecin, la blockchain joue le notaire.**
Le notaire ne garde pas les documents (les images restent hors chaîne), il garde leur empreinte SHA-256.

---

## 0. Préparation (la veille, puis 15 minutes avant)

### Images (dossier `samples/demo/`, ignoré par Git)

Extraites de `archive.zip` (dataset Kaggle `masoudnickparvar/brain-tumor-mri-dataset`, dossier `Testing/`).
Résultats **vérifiés sur le PC le 29/11/2026** avec le modèle 1.0.0 et le validateur 1.1.0 :

| Fichier | Rôle dans la démo | Résultat |
|---|---|---|
| `Te-gl_10.jpg` | cas accepté | gliome, confiance 1,0000 → **Accepté** |
| `Te-gl_1.jpg` | cas « Révision requise » | gliome, 0,8289 → **Révision requise** |
| `Te-gl_170.jpg` | (optionnel) erreur du modèle interceptée | « notumor », 0,4749 → **Rejeté** (c'est en réalité un gliome) |
| `Te-no_1.jpg` | (optionnel) cas « pas de tumeur » | « notumor », 1,0000 → **Accepté** (validateur 1.1.0) |
| `uniforme.png` | image invalide | **Rejeté**, arrêt avant l'IA |

Pour les récupérer à nouveau (archive dans les Téléchargements Windows) :

    cd ~/neurotrace && mkdir -p samples/demo && unzip -j -o /mnt/c/Users/MSI/Downloads/archive.zip Testing/glioma/Te-gl_10.jpg Testing/glioma/Te-gl_1.jpg Testing/glioma/Te-gl_170.jpg Testing/notumor/Te-no_1.jpg -d samples/demo

Générer l'image invalide (une image grise unie, sans contenu) :

    cd ~/neurotrace && source .venv/bin/activate && python -c "from PIL import Image; Image.new('L',(256,256),128).save('samples/demo/uniforme.png')"

### Lancer la chaîne complète (3 terminaux WSL)

**Terminal 1** : réseau Fabric neuf + chaincode (environ 2 minutes, doit finir par `12 OK, 0 KO`) :

    cd ~/neurotrace && bash blockchain/scripts/reset_all.sh

Puis vider le stockage hors chaîne : le registre vient d'être remis à zéro, les anciens dossiers de cas n'ont plus
d'empreinte correspondante (et ils fausseraient la numérotation `CASE_001`, `CASE_002`…).
**Attention : supprime tous les cas enregistrés sur le disque.**

    cd ~/neurotrace && find storage/cases -mindepth 1 -maxdepth 1 -name 'CASE_*' -exec rm -rf {} +

Clé partagée entre le gateway et l'API (créée une seule fois, jamais dans Git) :

    [ -f ~/.neurotrace_key ] || (openssl rand -hex 16 > ~/.neurotrace_key && chmod 600 ~/.neurotrace_key)

**Terminal 2** : gateway Fabric :

    cd ~/neurotrace/blockchain/gateway && GATEWAY_API_KEY=$(cat ~/.neurotrace_key) node server.js

**Terminal 3** : API + interface (charge le modèle au démarrage) :

    cd ~/neurotrace && source .venv/bin/activate && GATEWAY_API_KEY=$(cat ~/.neurotrace_key) python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

Ouvrir **http://localhost:8000** dans le navigateur Windows. Zoom du navigateur à 90 % si l'écran est petit.

### Check-list

- [ ] Terminal 1 : `12 OK, 0 KO`
- [ ] Terminal 2 : `Gateway NeuroTrace sur http://127.0.0.1:3000`
- [ ] Terminal 3 : `Application startup complete`
- [ ] La page s'ouvre, bandeau rouge « Prototype pédagogique, pas un diagnostic » visible
- [ ] Un 4ᵉ terminal ouvert dans `~/neurotrace` pour la fraude (scène 4)

---

## 1. Cas normal accepté (2 min) — `Te-gl_10.jpg`

**Faire** : « Choisir un fichier » → `Te-gl_10.jpg` → **Analyser**.

**Montrer** :
- « Cas créé : CASE_001 » : l'identifiant est pseudonymisé, aucun nom de patient, le nom du fichier n'est jamais enregistré.
- Statut **vert « Accepté »**, Gliome, confiance proche de 100 %.
- L'image prétraitée et Grad-CAM côte à côte.
- La chaîne de provenance : 7 boîtes, chacune avec son empreinte et son parent.
- **Vérifier l'intégrité** → **vert « Intégrité vérifiée »**.

**Dire** : « Quatre agents ont travaillé : prétraitement, IA et Grad-CAM, validation, traçabilité. L'orchestrateur
les enchaîne. Chaque étape produit un fichier, rangé hors chaîne, dont l'empreinte SHA-256 est enregistrée sur
Hyperledger Fabric. Chaque artefact pointe vers son parent : on sait d'où vient chaque résultat. »

## 2. Confiance faible → « Révision requise » (1,5 min) — `Te-gl_1.jpg`

**Faire** : analyser `Te-gl_1.jpg`.

**Montrer** : statut **orange « Révision requise »**, confiance 82,89 %, la raison affichée sous le statut.

**Dire** : « Le système ne tranche pas seul. On accepte automatiquement au-dessus de 0,99 (0,999 pour “pas de tumeur”,
parce qu'un faux “pas de tumeur” est plus grave). Entre 0,60 et ces seuils, un médecin doit relire.
Les seuils ont été choisis sur le jeu de validation. » Montrer Grad-CAM : la zone chaude recouvre la lésion,
mais **un exemple ne prouve rien**.

## 3. Image invalide, sans plantage (1,5 min) — `uniforme.png`

**Faire** : analyser `uniforme.png`.

**Montrer** : statut **rouge « Rejeté »**, « arrêt avant l'IA », raison « Image uniforme ». Dans la chaîne :
seuls **Original** et **Résultat** sont enregistrés, les étapes intermédiaires sont en pointillés.

**Dire** : « Le refus lui-même est tracé : on peut prouver plus tard qu'on a reçu cette image et pourquoi on l'a refusée. »

**Variante** (si le temps le permet) : envoyer un fichier qui n'est pas une image (un `.txt` renommé en `.png`) →
message « Échec : Image invalide », aucun cas créé.

## 4. Fraude détectée (3 min) — sur le cas de la scène 1

**Faire** (4ᵉ terminal) : sauvegarder puis falsifier la prédiction du cas accepté :

    cd ~/neurotrace && cp storage/cases/CASE_001/prediction.json /tmp/prediction.sauvegarde && sed -i 's/"predicted_class": "glioma"/"predicted_class": "notumor"/' storage/cases/CASE_001/prediction.json && grep predicted_class storage/cases/CASE_001/prediction.json

Dans la page : ouvrir **CASE_001** → **Vérifier l'intégrité**.

**Montrer** : **rouge « Modification détectée »**, fichier concerné `prediction.json`, empreinte enregistrée ≠
empreinte recalculée ; dans la chaîne, la boîte **Prédiction** devient rouge, les autres restent vertes.

**Dire** : « Quelqu'un a remplacé “gliome” par “pas de tumeur” dans le fichier. Il ne peut pas modifier
l'empreinte sur la blockchain : un artefact n'est jamais écrasé, et seule l'organisation Org1 peut écrire.
Un seul caractère changé donne une empreinte complètement différente. »

**Restaurer** puis revérifier (redevient vert) :

    cd ~/neurotrace && cp /tmp/prediction.sauvegarde storage/cases/CASE_001/prediction.json

## 5. (Optionnel) Erreur du modèle interceptée — `Te-gl_170.jpg`

**Faire** : analyser `Te-gl_170.jpg` → **Rejeté**, « Pas de tumeur » à 47 %.

**Dire honnêtement** : « C'est en réalité un gliome : le modèle se trompe, mais il est peu sûr de lui, et la validation
rejette le résultat. Elle ne rattrape pas tout : sur 1600 images de test, 88 % des erreurs sont interceptées, mais 10 erreurs très sûres d'elles ont été acceptées. »

## 6. Sous le capot (1 min)

Déplier **Détails techniques** : scores des 4 classes, les 7 contrôles de validation, et le **journal des agents**
(chaque action avec sa durée). « Ce journal est dans `final_result.json` : il est haché et ancré avec le résultat,
on ne peut pas le réécrire sans que la vérification le voie. »

---

## Questions probables du jury

| Question | Réponse courte |
|---|---|
| La blockchain garantit-elle que le diagnostic est juste ? | Non : elle prouve l'**intégrité** (rien n'a été modifié), pas l'exactitude médicale. |
| Pourquoi ne pas mettre les images sur la blockchain ? | Taille, confidentialité, et inutile : l'empreinte suffit à prouver qu'un fichier est intact. |
| Que montre Grad-CAM ? | Où le modèle a regardé (grille 7×7 agrandie, donc flou). Une aide visuelle, pas une segmentation. |
| Quelle précision ? | 94,75 % sur 1600 images de test jamais vues ; gliome moins bien reconnu (rappel 0,82). |
| D'où vient l'horodatage ? | De la transaction Fabric, identique sur tous les pairs ; il est proposé par le client, ce n'est pas une horloge certifiée. |
| Pourquoi un orchestrateur sans IA générative ? | Des règles explicites, qu'on peut auditer ligne par ligne ; un LLM n'apporterait rien ici. |
| Les seuils ont-ils été ajustés ? | Oui, sur le groupe validation seulement. Exemple : le contrôle « attention Grad-CAM trop diffuse » envoyait en relecture 60 « pas de tumeur » bien classés sans intercepter aucune erreur ; depuis la version 1.1.0, il ne s'applique plus à cette classe. Sur le test : 86,5 % acceptés, précision 99,28 %, 88 % des erreurs interceptées. |
| Limite principale du dataset ? | Les images « pas de tumeur » viennent d'une autre source : le modèle peut apprendre le style plutôt que la tumeur. |

## Plan B

- **Fabric ne démarre pas** : relancer `reset_all.sh`. En dernier recours, lancer l'API en mode simulé
  (`NEUROTRACE_SIM=1` au lieu de `GATEWAY_API_KEY=…` dans le terminal 3) et **le dire au jury**.
  En mode simulé, les fichiers sont dans un dossier temporaire : pour la fraude, remplacer
  `storage/cases/CASE_001` par `$(ls -d /tmp/neurotrace_api_*/CASE_001)`.
- **Le modèle ne se charge pas** (`ModelLoadError`) : vérifier que `ai/models/neurotrace_model.pt` est présent.
- **Une analyse renvoie une erreur 502** : le gateway (terminal 2) est arrêté ou la clé diffère entre les terminaux 2 et 3.
