# AGENTS.md — Conventions de travail (prospection-linkedin)

> **Source de vérité unique des conventions de ce dépôt.** Lue nativement par **Codex**, et par **Claude Code** via `CLAUDE.md`, qui l'importe (`@AGENTS.md`).
> **Socle commun** — les §0 à §6 sont le socle partagé par tous les projets : même texte partout, à quelques valeurs près (nom de la branche stable, contenu de la commande `porte`, outils de test), toutes rappelées en §7. La §7 est propre à ce dépôt.
> En cas de conflit entre ce fichier et le code : **s'arrêter et signaler**, ne jamais trancher en silence.

---

## 0. Règles pour les agents (Claude & Codex)

- **AGENTS.md fait foi.** Si une info manque (une règle, un choix d'archi, une valeur métier), **demander — ne jamais inventer**. Toute proposition de comblement est taguée `💡 [proposé — à valider]` dans la doc ou la PR.
- **Un agent = un ticket = une branche à la fois.** Deux agents ne travaillent jamais sur les mêmes fichiers en parallèle.
- **Revue croisée.** Faire relire le diff d'un agent par l'autre (ex. `/code-review` côté Claude) avant d'ouvrir la PR.
- **Commits : l'agent propose, le dev commite.** L'agent rédige le message de commit ; le dev le valide et commite lui-même (GitKraken). **Aucun footer `Co-Authored-By`.**
- **Jamais** de commit direct sur `main`/`dev`, **jamais** de `push`/`merge`/`tag` par un agent sans demande explicite.

### Plusieurs agents en parallèle

- **Le brief écrit le périmètre** : les fichiers que l'agent possède, et ceux auxquels il ne touche pas.
- **Un port de test par copie.** Chaque copie du dépôt (worktree) qui lance les tests fixe son port (`PORT_E2E=3101`, `3102`…). Sinon `reuseExistingServer` fait lire le serveur d'une autre copie, et la porte voit des tests verts sur un code qui n'est pas le sien.
- **Aucun relevé depuis une branche** (nombre de tests, couverture, compteurs) : il est périmé dès la fusion suivante. Les relevés se font une fois, sur `dev`, après la dernière fusion.
- **Fichiers partagés** (CHANGELOG, journal) : ajouter en fin de section ; un conflit se résout en gardant les deux côtés.
- **Numérotation partagée** (tickets, ADR) : le brief annonce le dernier numéro attribué, et on vérifie qu'un ID est libre avant de le poser. En cas de collision, celui qui est déjà fusionné garde son numéro.

---

## 1. Workflow Git

```
main  ← stable, taggué (vX.Y.Z) — PR depuis dev uniquement
  └── dev  ← intégration continue — PR depuis les branches de travail
        ├── feat/<TICKET_ID>      (ex. feat/dedup-url)
        ├── fix/<description>     (ex. fix/date-relative)
        └── chore/<description>   (maintenance, docs, deps, outillage)
```

- Pas de commit direct sur `main` ni `dev` → **tout passe par PR**.
- Une PR = un ticket (ou un lot cohérent de petits tickets liés).
- Branches de travail → `dev` : **squash merge**. `dev → main` : **merge classique** (préserve l'historique). Tag à chaque release.
- **Resync obligatoire après chaque `dev → main`** :
  ```bash
  git checkout dev && git merge --ff-only main && git push origin dev
  ```
  Check qui doit passer : `git log --oneline main..dev` **vide**.
- `wip:` autorisé pour un commit de session interrompue sur une branche de travail (squashé à la PR).

---

## 2. Conventional Commits

Format : `type(scope): description courte`

| Type | Quand l'utiliser |
|---|---|
| `feat` | nouvelle fonctionnalité visible |
| `fix` | correction de bug |
| `test` | ajout/modif de tests sans changement de code prod |
| `refactor` | restructuration sans changement de comportement |
| `chore` | maintenance, deps, scripts, config |
| `docs` | documentation seule |
| `style` | formatage (rien sur la logique) |
| `perf` | optimisation de performance |

Les **scopes** et la **langue des messages** sont propres au projet → voir §7.

---

## 3. Definition of Done (par type de ticket)

Vérifier **tous** les critères du type avant de fermer un ticket.

- **Feature (logique)** — code au pattern existant · **test unitaire** (logique pure) · **test fonctionnel** (action d'état) · **scénario** si la feature entre dans une boucle · **porte verte** (§5) · doc d'état à jour.
- **Feature (UI)** — respecte le design system / tokens · **smoke test de rendu** · pas de régression sur les écrans voisins · accessibilité minimum (`alt`, contraste) · capture si pertinent.
- **Bug fix** — **test de régression écrit AVANT le fix (TDD strict)** : il échoue d'abord, c'est ce qui prouve qu'il garde (§5) · tests verts après · stack trace originale notée dans le commit si pertinent.
- **Refactor** — tests existants verts (zéro changement de comportement) · pas de nouvelle dépendance injustifiée · taille du livrable stable (±5 %).
- **Data / contenu** — **test de structure** (champs requis, IDs uniques, références valides) · nommage cohérent (§7).
- **Docs / process** — markdown lisible · liens internes valides · CHANGELOG mis à jour si impact workflow.

---

## 4. Process de Pull Request

**Branche de travail → `dev`**
1. **Porte verte** (§5) sur la branche.
2. Push la branche (`git push -u origin <branche>`).
3. PR titrée **comme un commit** (`type(scope): …`).
4. Description = lien vers le ticket + changements clés + **comment tester** (étapes) + captures si UI. Une branche apporte ses tests, ou la PR dit pourquoi elle n'en a pas besoin.
5. Revue croisée (`/code-review` côté Claude) + auto-review du diff → **squash merge**.

**`dev → main` (release)**
1. `dev` porte une suite de features cohérente (pas un mix incomplet).
2. **🚦 Gate de release obligatoire** : porte verte sur `dev` + recette E2E du projet (§7) — sine qua non.
3. CHANGELOG : `[Unreleased] → [vX.Y.Z] - AAAA-MM-JJ`.
4. PR `dev → main` → **merge classique** → `git tag vX.Y.Z && git push --tags` → **resync `dev`** (§1).

---

## 5. Tests

**Pyramide** (unitaire → fonctionnel → scénarios → UI) :
- **Unitaire** — logique pure, testable sans mock (à côté du source).
- **Fonctionnel** — actions d'état / API (fichiers dédiés par domaine).
- **Scénarios** — multi-actions qui simulent un parcours réel.
- **UI** — rendu + navigation (smoke test obligatoire sur les flux critiques).

**Couverture visée** : logique pure ~90 % · le reste ≥ 80 % (au moins un test par action ou fonction publique) · UI = smoke + flux critiques.

**La porte — une seule commande avant toute fusion.**
- `porte` enchaîne tout ce qui doit être vert (lint/format, typage s'il y en a, tests, build, e2e) et **s'arrête à la première erreur**. Commande exacte : §7.
- On fusionne **parce que la porte est verte**, pas parce que le travail est fini — même pour un petit changement.
- Si un test échoue, on corrige le code — **jamais le test**, sauf à écrire pourquoi le test avait tort.
- La même commande tourne en local, dans le hook et en CI (§6) : ce qui est vert ici est vert là-bas.

**Une garde ne vaut que cassée au moins une fois.**
- Avant d'affirmer qu'un test protège quelque chose, le faire **échouer exprès** (casser le code ou l'attente), constater le rouge, puis rétablir.
- Obligatoire pour les **assertions négatives** (« n'apparaît pas », `toHaveCount(0)`, `not.toBeVisible()`, `assert x not in …`) : sur un mauvais sélecteur, elles passent à vide.

**E2E — Playwright (standard dès qu'il y a une interface).**
- Les parcours critiques se valident en **Playwright**, en vrai navigateur, et font partie de la porte.
- Tests **déterministes** : attendre les éléments (`await expect(locator)`), jamais de `waitForTimeout` fixe ; sélecteurs par rôle / `data-testid`, pas par classe CSS.
- Port paramétrable (`PORT_E2E`, §0) et serveur forcé en IPv4 (`127.0.0.1`) : sous Windows, `localhost` peut résoudre en `::1`.
- Parcours couverts et état du portage : §7.

---

## 6. Garde-fous (enforcement)

Les règles ci-dessus sont du *contexte* qu'un agent peut ne pas suivre. Pour les rendre **imposées** :

- **Pre-commit** : formatage + lint des fichiers indexés (outil et état : §7).
- **`/code-review`** (Claude Code) avant chaque PR — il lit ce fichier et `CLAUDE.md`.
- `💡 [proposé]` **Hook `PreToolUse`** pour imposer les règles dures : bloquer `git push` sur `main`/`dev`, refuser un nom de branche hors convention, et **exiger la porte verte avant un commit/merge**. (`/hooks` ou `.claude/settings.json`.)
- **CI** : exécute la même commande `porte` à chaque PR (état : §7).

---

## 7. Spécifique à ce dépôt (prospection-linkedin)

> **La seule section à remplacer pour réutiliser ce fichier dans un autre projet.**

- **Objet** : détecter les posts LinkedIn qui constituent une opportunité pour un profil, les scorer (filtres F1–F4, score tracé), produire des messages prêts à envoyer et un pipeline de suivi. Kit réutilisable (licence MIT) : seul `data/config.yaml` est propre à une personne.
- **Dépôt GitHub `rosariAdr/prospection_linkedin`, public**, recréé les 22 et 23 novembre 2026. L'historique d'origine est perdu. `main` porte le commit de création GitHub et un import v1.0.0 **anonymisé** (`afd55a5`) : noms de tiers, téléphones et organisations réelles y sont remplacés par des valeurs fictives. `dev` reçoit les PR en squash, depuis la #1. Seuls les trois fichiers autorisés de `data/` et `runs/` sont suivis.
- **Stack** : Python ≥ 3.10, `openpyxl`, `PyYAML` ; tests `pytest` (`requirements-dev.txt`). Scraping par **Claude in Chrome**, dans la session LinkedIn de la personne ; `scripts/harvester.js` (le code injecté dans la page) fait foi.
- **Branche stable** : `main` ; intégration sur `dev`. Les deux sont protégées sur GitHub : PR obligatoire (aucune approbation requise), les deux jobs `porte` verts et à jour avec la branche cible (mode strict), ni force push ni suppression. `enforce_admins` est désactivé exprès, parce que le resync du §1 est un push direct sur `dev` : un admin peut donc passer outre, et seule la discipline du §0 l'en empêche.
- **Porte** : `python -m pytest tests -q`. Chaque test correspond à un bug rencontré en production : un bug corrigé = un test de régression écrit avant le correctif (§3).
- **E2E** : sans objet, il n'y a pas d'interface. **Ne pas automatiser LinkedIn avec Playwright** : il faudrait saisir des identifiants, ce qui est interdit (ci-dessous). Le scraping reste dans la session Chrome de la personne.
- **CI / pre-commit** : GitHub Actions (`.github/workflows/porte.yml`) lance la porte à chaque PR vers `dev` ou `main` et à chaque push sur ces branches, sous Python 3.10 et 3.13. La porte comprend le contrôle anti-fuite (`tests/test_anti_fuite.py`, PL-08) : elle échoue si un fichier de `data/` ou `runs/` autre que les trois autorisés, un classeur, un export ou une copie de travail `.claude/` est suivi par git. Elle vérifie aussi la syntaxe de `scripts/harvester.js` (`tests/test_harvester.py`, `node --check`) ; sans `node`, ce test est sauté. Les deux jobs sont obligatoires avant fusion (protection ci-dessus). Pas de pre-commit pour l'instant.
- **Process allégé — en vigueur depuis le 10/12/2026 (décidé par Adrian, repris de `facturation_auto`).** Il prime sur les règles plus lourdes de ce fichier (revue, tests, porte pendant le développement, travail en parallèle).
  - **Lots** : une session porte 2 ou 3 tickets liés, regroupés par zone de code, dans une seule PR (§1 « lot cohérent ») ; une seule session de code à la fois, pour éviter les rebases.
  - **Tests ciblés, écrits au fil du code** : pour chaque ticket, un parcours sur données fictives qui vérifie son critère ; des tests unitaires seulement pour la logique délicate (clés de déduplication, dates relatives, scoring, écriture du MASTER et de l'historique) ; pas de listes exhaustives de cas limites. Un bug corrigé garde son test de régression écrit avant le correctif (porte, ci-dessus). `💡 [proposé — à valider]` Systématique : un test qui prouve qu'un historique et un MASTER déjà finalisés se relisent à l'identique (aucun post déjà vu ne revient comme nouveau, aucune ligne perdue), sauf changement voulu et annoncé.
  - **Garde cassée une fois** (§5) : seulement la garde principale du critère de chaque ticket, notée dans la PR. Le contrôle anti-fuite (PL-08) reste entier.
  - **Porte** : pendant le développement, seuls les tests touchés (`python -m pytest tests -k …`, fichiers visés) ; la banque complète une fois avant le push, puis la CI. Les deux jobs de la CI (Python 3.10 et 3.13) restent obligatoires : la protection de branche les exige.
  - **Revue** : courte par défaut (un relecteur ou `/code-review` niveau moyen, au regard du critère du ticket, sans agents de vérification) ; seuls bloquent une sortie fausse, une régression ou une règle de ce fichier enfreinte, le reste est noté pour la revue du lot. `💡 [proposé — à valider]` Renforcée, par un seul relecteur dont l'agent qui fusionne vérifie les constats, si la PR touche les données de tiers (ce qui va dans git, anti-fuite), la déduplication, l'historique en ajout seul, le mode partagé et son verrou, ou une règle non négociable.
  - **Suivi et 💡** : journal et suivi mis à jour une fois par vague, pas à chaque PR ; une seule liste de `💡` à valider par Adrian à la fin de chaque vague.
  - **Recette** : à la fin d'un lot, `prepare` puis `finaliser` sur une copie hors dépôt des vraies données (mode partagé), sans nouveau run LinkedIn : un run reste soumis au GO explicite.
- **Scopes de commit** : `cles`, `dates`, `config`, `dedup`, `verify`, `workbook`, `run`, `donnees`, `harvester`, `templates`, `docs`, `tests`. Messages **en français**.
- **Données personnelles (non négociable)** : les posts collectés contiennent des noms, des profils et des adresses de **tiers qui n'ont pas consenti** à figurer dans un dépôt. `data/` et `runs/` ne vont **jamais dans git** (seuls `data/README.md`, `data/.gitkeep` et `runs/.gitkeep` y sont). Le dépôt porte la méthode, jamais les données.
- **Emplacement des données** (`prospection/emplacements.py`) : deux modes, annoncés en première ligne de chaque commande. **Local** (par défaut, comportement d'origine) : `data/` et `runs/` sous la racine du dépôt. **Partagé** (plusieurs PC) : un dossier hors du dépôt, synchronisé par un Drive, désigné par `--donnees` ou par la variable `PROSPECTION_DONNEES` ; il contient `config.yaml` (la config de ce mode), `historique/`, `runs/`, `classeurs/` et le marqueur `.prospection-donnees`, créés par `initialiser-donnees`. *Contrôlé* : un dossier de données situé dans le dépôt ou dans un arbre git est refusé ; après migration, `data/MIGRE_VERS_PARTAGE.txt` arrête le mode local ; la porte refuse aussi tout fichier de ce dossier suivi par git (segment `runs`, `historique` ou `classeurs` à toute profondeur, `verrou*.json`, marqueurs, toute config `config*.yaml` sauf un gabarit `templates/<nom>.example.yaml`, `*.pdf`). En mode partagé, un run n'écrit que ses propres fichiers (ajout seul), un fichier illisible ou une copie en conflit dans une zone critique bloque, et un verrou évite qu'un PC lance un run pendant qu'un autre n'a pas fini. Ce n'est pas un verrou distribué : il couvre l'oubli, pas la course à la seconde. Mode opératoire : `docs/10-run-recurrent.md` §7. `💡 [proposé — à valider]` **liste d'effacement RGPD** (PL-11) : l'historique est en ajout seul, et une ligne supprimée du MASTER revient au `finaliser` suivant. Une demande d'effacement d'un tiers ne se satisfait donc pas en supprimant une ligne : il faudrait une liste d'effacement (clé de contenu, URL, auteur), lue par `prepare` et `finaliser`, qui écarte ces lignes et les purge de l'historique, des runs et des classeurs. Hors périmètre de `feat/donnees-drive`.
- **Source de vérité visée : `data/config.yaml`** (profil, filtres, grille de scoring, seuils, blacklist, search plan). Les scripts le lisent, les documents l'expliquent : une configuration recopiée finit par diverger. **L'objectif n'est pas encore atteint** (PL-04) : les limites de longueur des messages sont codées en dur (`prospection/verify.py`, `LIMITES`), la section `messages` du gabarit n'est lue par aucun script, et des valeurs sont recopiées dans `docs/03`, `docs/04` et `docs/05`. Une valeur changée dans la config n'y est donc pas reportée.
- **Règles non négociables** (détail dans `README.md`). Le code n'en contrôle qu'une partie ; les autres reposent sur la discipline des agents et de la personne :
  - **Aucune action publique automatique** — like, commentaire, publication, message, candidature : le système produit des brouillons, l'humain décide. *Procédurale* : aucun script n'en fait, mais rien n'empêche un agent qui pilote Chrome d'en faire.
  - **Jamais de saisie d'identifiants LinkedIn**, sous aucun prétexte. *Procédurale.*
  - **Jamais de run sans GO explicite.** Un run interrompu reprend au mot-clé suivant, jamais depuis le début. *Procédurale* : `prepare` signale un run incomplet (mots-clés non traités qu'aucune reprise n'a couverts), mais ne reprend rien lui-même. ⚠️ En tension avec la veille « full-auto » de `docs/07-automatisations.md` (§2-A) : la portée d'un GO pour une veille planifiée reste à trancher dans le Decision Log (PL-07).
  - Toujours conserver le **permalien du post**, jamais l'URL de recherche. *Contrôlée* : `controler()` (`prospection/verify.py`) bloque le livrable si `url_post` est vide ou contient `search/results`. Il ne distingue un permalien ni d'un lien court `lnkd.in`, ni d'une autre URL LinkedIn (profil, fil d'actualité).
  - Déduplication **par contenu et par URL**, systématiquement. *Contrôlée* : `prospection/dedup.py`, puis le MASTER (`prospection/workbook.py`). La clé de contenu porte sur le corps du post seul, sans l'en-tête ni la date relative (`prospection/cles.py`, PL-01).
  - **Chaque score est tracé** : le détail du calcul figure en colonne. *Contrôlée en partie* : `controler()` refuse un `commentaire_scoring` vide quand le score est positif ; rien ne vérifie que ce détail correspond au score.
  - **Ne jamais inventer** de fait sur la personne, ni promettre une compétence qu'elle n'a pas. *Procédurale.*
- **Pièges connus** (README) : la date relative (c'est la *dernière* occurrence suivie de `•` qui fait foi) · les liens raccourcis `lnkd.in/p/…`, différents à chaque capture · la fausse parallélisation (les appels d'agents se lancent dans **un seul bloc**) · la configuration recopiée.
- **Docs de référence** : `README.md` · `docs/01`…`10` (processus, config, scoring, recette de scraping, messages, classeur, automatisations, retour d'expérience, démarrer un profil, run récurrent et données partagées) · `data/README.md` · `CHANGELOG.md`.
