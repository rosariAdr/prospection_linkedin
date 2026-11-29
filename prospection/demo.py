"""Démo rejouable hors ligne : deux runs fictifs, en mode partagé, chaque garde-fou en action.

    python -m prospection.run demo

Crée un dossier temporaire, l'initialise comme un dossier de données partagé (marqueur,
`config.yaml`, `historique/`, `runs/`, `classeurs/`) et y enchaîne les vraies commandes :
`lots --run`, `prepare` sur des JSON d'agents fictifs, un scoring simulé (des `scored_*.json`
écrits par la démo), puis `finaliser`. Le compte rendu donne la sortie de chaque commande, puis
le bilan : pour chaque garde-fou, ce qui a été écarté ou bloqué, et pourquoi.

Aucun réseau, ni Chrome, ni LinkedIn. La démo passe toujours son propre `--donnees` : elle
ignore `PROSPECTION_DONNEES` et ne touche jamais au vrai dossier de données. Le dossier
temporaire est gardé, pour ouvrir le classeur produit ; il se supprime à la main. Noms,
annonces et liens sont inventés : le dépôt est public.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import openpyxl

from .cles import cle_contenu
from .emplacements import MARQUEUR, DossierDonneesDansLeDepot, garde_hors_depot
from .run import main

R1, R2 = "02-11-2026", "09-11-2026"
CONFIG = """\
version: 1
profil: {nom: "Personne Fictive"}
blacklist:
  organisations: ["Ecole Interdite"]
  en_observation: ["Ecole Surveillee"]
scoring: {seuil_conservation: 3, seuil_redaction: 5}
search_plan:
  lots:
    A: ["formateur data", "intervenant data"]
    B: ["formateur python", "vacataire statistiques"]
"""
RECHERCHE = "https://www.linkedin.com/search/results/content/?keywords=formateur%20data"

# auteur : (mot-clé, corps du post, score, détail du score) ; tout est inventé
POSTS = {
    "Ecole Alpha": ("formateur data", "Nous recherchons un formateur data pour un module de "
                    "trente heures au second semestre. Candidatures en message privé.",
                    10, "+4 intention claire +3 métier data +3 zone"),
    "Ecole Interdite": ("formateur data", "Recherche intervenant en analyse de données pour une "
                        "classe de master, démarrage en janvier.", 9, "+4 intention +3 métier +2 zone"),
    "Ecole Gamma": ("formateur data", "Retour sur notre journée portes ouvertes : merci à tous "
                    "les participants, à l'année prochaine !", 2, "+2 secteur, aucune annonce"),
    "Ecole Surveillee": ("formateur python", "Nous cherchons un vacataire pour un cours "
                         "d'introduction à Python, campus du centre-ville.", 7,
                         "+3 intention +2 métier +2 zone"),
    "Ecole Beta": ("vacataire statistiques", "Appel à intervenants pour des ateliers de "
                   "statistiques descriptives, format et dates à définir.", 4,
                   "+2 intention vague +2 métier"),
    "Ecole Delta": ("intervenant data", "Besoin d'un intervenant data pour encadrer des projets "
                    "étudiants au printemps, volume horaire à définir.", 8,
                    "+3 intention +3 métier +2 zone"),
    "Ecole Epsilon": ("intervenant data", "Recherche formateur en science des données pour une "
                      "session intensive de deux semaines.", 9, "+4 intention +3 métier +2 format"),
    "Ecole Zeta": ("formateur python", "Nous recrutons un formateur Python pour une classe de "
                   "BTS, rentrée de février.", 8, "+4 intention +2 métier +2 échéance"),
    "Ecole Eta": ("vacataire statistiques", "Cours de statistiques à pourvoir en licence, quelques "
                  "séances à distance possibles.", 6, "+3 intention +2 métier +1 distance"),
}
# lien court de l'annonce d'Ecole Alpha : il change à chaque capture (piège connu du README)
LIEN_ALPHA = {R1: "https://lnkd.in/p/demoAAA1", R2: "https://lnkd.in/p/demoAAA2"}
# run 2 : ce que l'agent de scoring a mal fait, et que `finaliser` doit refuser
FAUTES = {
    "Ecole Epsilon": {"reponse_commentaire_linkedin":
                      "Votre annonce correspond à mon parcours, joignable au 06 00 00 00 00."},
    "Ecole Zeta": {"url_post": RECHERCHE},
    "Ecole Eta": {"commentaire_scoring": ""},
}


@dataclass
class Etape:
    id: str
    note: str
    argv: list[str]
    code: int
    sortie: str  # stdout et stderr, dans l'ordre


@dataclass
class Garde:
    nom: str
    vu: bool
    detail: str


@dataclass
class Demo:
    dossier: str
    donnees: str
    etapes: list[Etape] = field(default_factory=list)
    gardes: list[Garde] = field(default_factory=list)
    duree: float = 0.0

    def etape(self, id_: str) -> Etape:
        return next(e for e in self.etapes if e.id == id_)


# --- jeu de données fictif ---------------------------------------------------------------------

def _slug(auteur: str) -> str:
    return auteur.lower().replace(" ", "-")


def _candidat(auteur: str, run: str, date_rel: str = "3 j") -> dict[str, Any]:
    mot_cle, corps, _, _ = POSTS[auteur]
    return {
        "mot_cle": mot_cle, "auteur": auteur,
        "profil": f"https://www.linkedin.com/company/{_slug(auteur)}/",
        "url_post": LIEN_ALPHA[run] if auteur == "Ecole Alpha"
        else f"https://www.linkedin.com/posts/{_slug(auteur)}_activity-0000000000000000001/",
        "date_rel": date_rel,
        # innerText d'une carte : en-tête (auteur, abonnés, date relative suivie de « • »), corps
        "texte": f"{auteur}\n1 200 abonnés\n{date_rel} • \n{corps}",
    }


def _ecrire_json(chemin: str, contenu: Any) -> None:
    with open(chemin, "w", encoding="utf-8") as fh:
        json.dump(contenu, fh, ensure_ascii=False, indent=1)


def _lot(donnees: str, run: str, nom: str, traites: list[str], non_traites: list[str],
         candidats: list[dict[str, Any]]) -> None:
    """JSON d'un agent de scraping, au schéma du §12 de la recette (docs/04)."""
    _ecrire_json(os.path.join(donnees, "runs", run, f"{nom}.json"), {
        "batch": nom, "date_run": datetime.strptime(run, "%d-%m-%Y").date().isoformat(), "filtre": "past-week", "mots_cles_traites": traites,
        "mots_cles_non_traites": non_traites, "nb_candidats": len(candidats),
        "candidats": candidats, "rejetes": [],
    })


def _ligne(c: dict[str, Any]) -> dict[str, Any]:
    """Ligne scorée d'un candidat de `a_scorer.json` : ce qu'écrirait un agent de scoring."""
    a = c["auteur"]
    _, corps, score, detail = POSTS[a]
    p = {
        "post_extrait": corps[:120], "url_post": c["url_post"], "url_profil_auteur": c["profil"],
        "auteur": a, "date": c["date_rel"], "mail": "", "taux_horaire": "à déterminer",
        "localisation": "Ville Fictive", "score_pertinence": score,
        "mot_cle_recherche": c["mot_cle"], "type_opportunite": "annonce directe",
        "echeance": "à qualifier", "deal_breaker": "", "commentaire_scoring": detail,
        "cle_contenu": c["cle_contenu"],  # recopiée de a_scorer.json, jamais recalculée
        "reponse_commentaire_linkedin": "", "note_invitation_200": "", "note_invitation_300": "",
        "message_linkedin": "", "reponse_mail": "",
    }
    if score > 5:  # au-dessus du seuil de rédaction : des brouillons, jamais envoyés
        p.update({
            "reponse_commentaire_linkedin": "Votre annonce correspond à mon parcours de "
                                            "formateur data : je vous écris en message privé.",
            "note_invitation_200": "Bonjour, formateur data et Python, votre annonce m'intéresse. "
                                   "Au plaisir d'échanger. Personne Fictive",
            "note_invitation_300": "Bonjour, ingénieur data et formateur depuis plusieurs années, "
                                   "votre annonce m'intéresse. Au plaisir d'échanger. Personne Fictive",
            "message_linkedin": "Bonjour,\nVotre annonce a retenu mon attention.\nJe suis "
                                "formateur data et Python.\nPersonne Fictive",
        })
    return p


def _scorer(donnees: str, run: str, fautes: dict[str, dict[str, Any]] | None = None) -> None:
    """Scoring simulé : relit `a_scorer.json`, écrit `scored_A.json` (avec `fautes` éventuelles)."""
    d = os.path.join(donnees, "runs", run)
    with open(os.path.join(d, "a_scorer.json"), encoding="utf-8") as fh:
        posts = [_ligne(c) for c in json.load(fh)]
    for p in posts:
        p.update((fautes or {}).get(p["auteur"], {}))
    _ecrire_json(os.path.join(d, "scored_A.json"), {"posts": posts})


def _initialiser(donnees: str) -> None:
    """Dossier de données partagé, fait à la main : `initialiser-donnees` copierait le data/ local."""
    os.makedirs(donnees)  # jamais un dossier existant
    for s in ("historique", "runs", "classeurs"):
        os.makedirs(os.path.join(donnees, s))
    _ecrire_json(os.path.join(donnees, MARQUEUR), {"version": 1})
    with open(os.path.join(donnees, "config.yaml"), "w", encoding="utf-8") as fh:
        fh.write(CONFIG)


def _supprimer_du_master(classeur: str, auteur: str) -> None:
    """Ce qu'il ne faut pas faire : supprimer une ligne du MASTER au lieu de la passer en NON."""
    wb = openpyxl.load_workbook(classeur)
    ws = wb["MASTER"]
    i = [c.value for c in ws[1]].index("auteur")
    for n, r in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
        if r[i] == auteur:
            ws.delete_rows(n)
            break
    wb.save(classeur)


def _onglet(classeur: str, nom: str) -> list[dict[str, Any]]:
    # pas de read_only : il garderait le fichier ouvert, et Windows refuserait de le réécrire
    lignes = openpyxl.load_workbook(classeur)[nom].iter_rows(values_only=True)
    cols = next(lignes)
    return [dict(zip(cols, r)) for r in lignes]


def _lire_json(*parties: str) -> Any:
    with open(os.path.join(*parties), encoding="utf-8") as fh:
        return json.load(fh)


# --- rejeu -------------------------------------------------------------------------------------

def rejouer(dossier: str) -> Demo:
    """Rejoue les deux runs dans `dossier/donnees` (créé ici) et dresse le bilan des garde-fous."""
    debut = time.perf_counter()
    demo = Demo(dossier=os.path.abspath(dossier), donnees=os.path.join(os.path.abspath(dossier), "donnees"))
    donnees = demo.donnees
    _initialiser(donnees)

    def lancer(id_: str, note: str, *argv: str) -> Etape:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = main(["--donnees", donnees, *argv])  # toujours le dossier de la démo
        demo.etapes.append(Etape(id_, note, list(argv), code, out.getvalue()))
        return demo.etapes[-1]

    def verrou() -> str:
        return _lire_json(donnees, "verrou.json")["etat"]

    def rapport_prepare(run: str) -> dict[str, Any]:
        return _lire_json(donnees, "runs", run, "rapport_prepare.json")

    # --- run 1 ---------------------------------------------------------------------------------
    lancer("lots-1", f"Run 1 ({R1}) : répartir les mots-clés entre deux agents ; le run prend "
           "le verrou du dossier partagé.", "lots", "--run", R1, "--agents", "2")
    verrou_pris = verrou() == "pris"
    _lot(donnees, R1, "A", ["formateur data"], ["intervenant data"],
         [_candidat(a, R1) for a in ("Ecole Alpha", "Ecole Interdite", "Ecole Gamma")])
    _lot(donnees, R1, "B", ["formateur python", "vacataire statistiques"], [],
         [_candidat(a, R1) for a in ("Ecole Surveillee", "Ecole Beta")])
    e = lancer("prepare-1-incomplet", "L'agent du lot A est interrompu avant « intervenant "
               "data » (mots_cles_non_traites) ; le lot B finit. Premier run : l'historique est "
               "vide, l'avertissement est attendu.", "prepare", "--run", R1)
    incomplet = rapport_prepare(R1)["mots_cles_non_traites"] == ["intervenant data"] and (
        "RUN INCOMPLET" in e.sortie)
    _lot(donnees, R1, "A2", ["intervenant data"], [], [_candidat("Ecole Delta", R1)])
    lancer("prepare-1", "Reprise au mot-clé suivant (lot A2), jamais depuis le début ; on "
           "relance prepare.", "prepare", "--run", R1)
    repris = not rapport_prepare(R1)["run_incomplet"]
    concurrent = lancer("concurrent", f"Pendant le run 1, quelqu'un lance le run suivant ({R2}).",
                        "lots", "--run", R2, "--agents", "2")
    _scorer(donnees, R1)
    fin1 = lancer("finaliser-1", "Scoring simulé (scored_A.json écrit par la démo), puis "
                  "finaliser.", "finaliser", "--run", R1)
    libre_1 = verrou() == "libre"
    master_1 = _onglet(os.path.join(donnees, "classeurs", f"prospection_{R1}.xlsx"), "MASTER")

    # --- entre les deux runs : une ligne supprimée à la main --------------------------------
    _supprimer_du_master(os.path.join(donnees, "classeurs", f"prospection_{R1}.xlsx"), "Ecole Beta")

    # --- run 2 ---------------------------------------------------------------------------------
    lancer("lots-2", f"Run 2 ({R2}), une semaine plus tard. Entre-temps, la ligne Ecole Beta a "
           "été supprimée à la main du MASTER du run 1 (au lieu de validation=NON).",
           "lots", "--run", R2, "--agents", "2")
    _lot(donnees, R2, "A", ["formateur data", "intervenant data"], [],
         [_candidat("Ecole Alpha", R2, "1 sem"), _candidat("Ecole Epsilon", R2)])
    _lot(donnees, R2, "B", ["formateur python", "vacataire statistiques"], [],
         [_candidat(a, R2) for a in ("Ecole Zeta", "Ecole Eta")])
    lancer("prepare-2", "L'annonce d'Ecole Alpha est recapturée : « 1 sem » au lieu de « 3 j », "
           "nouveau lien lnkd.in.", "prepare", "--run", R2)
    connus = rapport_prepare(R2)["deja_connus"]
    a_scorer_2 = [c["auteur"] for c in _lire_json(donnees, "runs", R2, "a_scorer.json")]
    alpha = [c for run in (R1, R2) for c in _lire_json(donnees, "runs", run, "A.json")["candidats"]
             if c["auteur"] == "Ecole Alpha"]
    cles_alpha = {cle_contenu(c["auteur"], c["texte"]) for c in alpha}
    _scorer(donnees, R2, FAUTES)
    bloque = lancer("finaliser-2-bloque", "Le scoring simulé contient trois fautes : un "
                    "téléphone dans un commentaire public, une URL de recherche au lieu du "
                    "permalien, un score sans son détail.", "finaliser", "--run", R2)
    classeur_2 = os.path.join(donnees, "classeurs", f"prospection_{R2}.xlsx")
    rien_ecrit = verrou() == "pris" and not os.path.exists(classeur_2) and not os.path.exists(
        os.path.join(donnees, "historique", f"DELTA_{R2}.csv"))
    _scorer(donnees, R2)
    fin2 = lancer("finaliser-2", "L'agent de scoring corrige les trois lignes ; on relance "
                  "finaliser.", "finaliser", "--run", R2)

    # --- bilan ---------------------------------------------------------------------------------
    master = _onglet(classeur_2, "MASTER") if os.path.exists(classeur_2) else []
    auteurs = [str(p["auteur"]) for p in master]
    surveillee = next((p for p in master if p["auteur"] == "Ecole Surveillee"), {})
    tous = {str(v) for nom in ("MASTER", f"DELTA_{R2}", "SUIVI_LEADS") if master
            for p in _onglet(classeur_2, nom) for v in p.values()}

    def anomalie(texte: str) -> bool:
        return bloque.code == 2 and texte in bloque.sortie

    demo.gardes = [
        Garde("Verrou de run",
              verrou_pris and concurrent.code == 3 and libre_1 and verrou() == "libre",
              f"pris par `lots --run {R1}` ; `lots --run {R2}` lancé pendant le run 1 refusé "
              f"(code {concurrent.code}, OCCUPÉ) ; libéré par chaque `finaliser`"),
        Garde("Run incomplet", incomplet and repris,
              "lot A interrompu avant « intervenant data » : RUN INCOMPLET au premier prepare, "
              "run complet après la reprise (lot A2)"),
        Garde("Clé de contenu",
              connus == 1 and len(alpha) == 2 and len(cles_alpha) == 1
              and "Ecole Alpha" not in a_scorer_2,
              f"Ecole Alpha recapturée au run 2 (« 1 sem », lien lnkd.in changé) : même clé de "
              f"contenu {next(iter(cles_alpha), '?')}, écartée comme déjà connue "
              f"(deja_connus={connus})"),
        Garde("F4 blacklist",
              "écarté (F4 blacklist) : Ecole Interdite" in fin1.sortie
              and bool(master) and "Ecole Interdite" not in tous,
              "Ecole Interdite (score 9) écartée à finaliser : organisation en blacklist, "
              "jamais livrée ni réinjectée"),
        Garde("F4 en observation",
              str(surveillee.get("commentaire_scoring", "")).startswith(
                  "⚠ organisation EN OBSERVATION"),
              "Ecole Surveillee gardée, avertissement « EN OBSERVATION » en tête de "
              "commentaire_scoring : dernière tentative avant la blacklist"),
        Garde("Seuil de conservation",
              "sous le seuil de conservation" in fin1.sortie and bool(master) and "Ecole Gamma" not in tous,
              "Ecole Gamma (score 2, seuil de conservation 3) retirée du livrable"),
        Garde("Téléphone en commentaire public",
              anomalie("Ecole Epsilon — téléphone dans un commentaire public"),
              "Ecole Epsilon : un numéro dans le brouillon de commentaire public bloque le "
              "livrable"),
        Garde("Permalien", anomalie("Ecole Zeta — URL de recherche au lieu d'un permalien"),
              "Ecole Zeta : URL search/results au lieu du permalien du post, bloquée"),
        Garde("Score tracé",
              anomalie("Ecole Eta — commentaire_scoring vide alors que le score est positif"),
              "Ecole Eta : score 6 sans le détail de son calcul, bloqué"),
        Garde("Livrable bloqué", bloque.code == 2 and rien_ecrit and fin2.code == 0,
              f"finaliser du run 2 refusé (code {bloque.code}) : ni classeur ni DELTA écrits, "
              "verrou gardé ; une fois les lignes corrigées, il passe"),
        Garde("Réinjection",
              "réinjectées depuis l'historique : 1" in fin2.sortie and "Ecole Beta" in auteurs,
              f"Ecole Beta, supprimée à la main du MASTER, réinjectée depuis "
              f"historique/DELTA_{R1}.csv, avec un avertissement"),
        Garde("MASTER cumulatif",
              len(master_1) == 4 and len(auteurs) == 7
              and set(auteurs) >= {str(p["auteur"]) for p in master_1},
              f"MASTER du run 2 : {len(auteurs)} lignes, les {len(master_1)} du run 1 et les "
              f"{len(auteurs) - len(master_1)} nouvelles du run 2"),
    ]
    demo.duree = time.perf_counter() - debut
    return demo


# --- compte rendu ------------------------------------------------------------------------------

def rapport(demo: Demo) -> str:
    l = [
        "DÉMO — pipeline de prospection rejoué hors ligne, données fictives, mode partagé",
        f"dossier de données de la démo : {demo.donnees}",
        "(la démo passe toujours son propre --donnees : PROSPECTION_DONNEES et un --donnees "
        "donné sont ignorés)",
    ]
    for i, e in enumerate(demo.etapes, 1):
        l += ["", f"── {i}. {e.note}",
              f"$ python -m prospection.run --donnees <dossier> {' '.join(e.argv)}   → code {e.code}"]
        l += [f"  | {x}" for x in e.sortie.rstrip().splitlines()]
    vus = sum(g.vu for g in demo.gardes)
    l += ["", "══ Bilan des garde-fous ══"]
    l += [f"[{'vu' if g.vu else 'NON VU'}] {g.nom} — {g.detail}" for g in demo.gardes]
    l += ["", f"{vus}/{len(demo.gardes)} garde-fous vus · 2 runs · {demo.duree:.1f} s",
          f"classeur final : {os.path.join(demo.donnees, 'classeurs', f'prospection_{R2}.xlsx')}",
          f"dossier gardé pour consultation, à supprimer à la main : {demo.dossier}"]
    return "\n".join(l)


def cmd_demo(args: argparse.Namespace) -> int:
    """Code 0 si chaque garde-fou a été vu, 2 sinon."""
    # sortie redirigée vers un fichier sous Windows (cp1252) : « ⚠ » ne doit pas faire planter
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    dossier = tempfile.mkdtemp(prefix="prospection-demo-")
    try:  # les commandes prennent le répertoire courant pour le dépôt : le dossier doit être hors de lui
        garde_hors_depot(dossier, os.getcwd())
    except DossierDonneesDansLeDepot as exc:
        os.rmdir(dossier)
        print(f"BLOQUANT : {exc} Lancer la démo depuis la racine du dépôt.", file=sys.stderr)
        return 2
    demo = rejouer(dossier)
    print(rapport(demo))
    return 0 if all(g.vu for g in demo.gardes) else 2
