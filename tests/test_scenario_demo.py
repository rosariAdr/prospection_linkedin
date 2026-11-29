"""Scénario : la démo rejouable (`python -m prospection.run demo`).

Deux runs fictifs, en mode partagé, dans un dossier temporaire : `lots`, `prepare`, scoring
simulé, `finaliser`. Ces tests vérifient que chaque garde-fou est vu en action, les compteurs
des commandes et le contenu du classeur final (MASTER, DELTA, SUIVI_LEADS). Tout est fictif et
reste dans `tmp_path` : ni réseau, ni Chrome, ni vrai dossier de données.
"""
import json
import os
import socket
import tempfile

import openpyxl
import pytest

from prospection import demo
from prospection.cles import cle_contenu
from prospection.emplacements import MARQUEUR
from prospection.run import main

R1, R2 = demo.R1, demo.R2
GARDES = [
    "Verrou de run", "Run incomplet", "Clé de contenu", "F4 blacklist", "F4 en observation",
    "Seuil de conservation", "Téléphone en commentaire public", "Permalien", "Score tracé",
    "Livrable bloqué", "Réinjection", "MASTER cumulatif",
]
ECARTEES = ("Ecole Interdite", "Ecole Gamma")  # blacklist F4, sous le seuil de conservation


@pytest.fixture(scope="module")
def rejeu(tmp_path_factory):
    """Un seul rejeu pour le module : il écrit deux classeurs, inutile de le refaire à chaque test."""
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("PROSPECTION_DONNEES", raising=False)
        return demo.rejouer(str(tmp_path_factory.mktemp("demo")))


def _onglet(chemin, nom):
    ws = openpyxl.load_workbook(chemin)[nom]
    cols = [c.value for c in ws[1]]
    return [dict(zip(cols, r)) for r in ws.iter_rows(min_row=2, values_only=True)]


def _json(*parties):
    with open(os.path.join(*parties), encoding="utf-8") as fh:
        return json.load(fh)


def _arbre(racine):
    return {str(p.relative_to(racine)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in racine.rglob("*") if p.is_file()}


# --- bilan -------------------------------------------------------------------------------------

def test_chaque_garde_fou_est_vu_en_action(rejeu):
    assert [g.nom for g in rejeu.gardes] == GARDES
    assert [g.nom for g in rejeu.gardes if not g.vu] == []


def test_le_rapport_nomme_chaque_garde_et_ce_qu_il_a_ecarte(rejeu):
    texte = demo.rapport(rejeu)
    for nom in GARDES:
        assert f"[vu] {nom}" in texte
    assert "[NON VU]" not in texte
    for auteur in ECARTEES + ("Ecole Epsilon", "Ecole Zeta", "Ecole Eta", "Ecole Beta"):
        assert auteur in texte
    assert f"{len(GARDES)}/{len(GARDES)} garde-fous vus" in texte
    assert "PROSPECTION_DONNEES" in texte  # la démo dit qu'elle ignore la variable


def test_le_rejeu_tient_en_moins_de_30_secondes(rejeu):
    assert 0 < rejeu.duree < 30


# --- run 1 : run interrompu, verrou --------------------------------------------------------------

def test_run_interrompu_signale_incomplet_jusqu_a_la_reprise(rejeu):
    avant, apres = rejeu.etape("prepare-1-incomplet"), rejeu.etape("prepare-1")
    assert avant.code == 0 and "bruts=5" in avant.sortie
    assert "RUN INCOMPLET : 1 mot(s)-clé(s) non traité(s) : intervenant data" in avant.sortie
    assert apres.code == 0 and "RUN INCOMPLET" not in apres.sortie
    assert "bruts=6 hors_fenetre=0 deja_connus=0 doublons_internes=0 nouveaux=6" in apres.sortie
    rap = _json(rejeu.donnees, "runs", R1, "rapport_prepare.json")
    assert rap["run_incomplet"] is False and rap["mots_cles_non_traites"] == []
    assert rap["mots_cles_sans_resultat"] == []


def test_le_verrou_refuse_un_second_run_puis_se_libere(rejeu):
    assert rejeu.etape("lots-1").code == 0 and "verrou : pris" in rejeu.etape("lots-1").sortie
    concurrent = rejeu.etape("concurrent")
    assert concurrent.code == 3 and "OCCUPÉ" in concurrent.sortie
    assert "dossier du run" not in concurrent.sortie  # refusé avant de créer le dossier du run
    assert "verrou libéré" in rejeu.etape("finaliser-1").sortie
    assert "verrou libéré" in rejeu.etape("finaliser-2").sortie
    assert _json(rejeu.donnees, "verrou.json")["etat"] == "libre"


def test_finaliser_run_1_ecarte_f4_et_sous_seuil(rejeu):
    sortie = rejeu.etape("finaliser-1").sortie
    assert rejeu.etape("finaliser-1").code == 0
    assert "écarté (F4 blacklist) : Ecole Interdite (score 9)" in sortie
    assert "1 ligne(s) sous le seuil de conservation, retirées du livrable" in sortie
    assert "delta=4 ajoutes_master=4 nouveaux_leads=3 master_total=4 leads_total=3" in sortie


# --- run 2 : recapture, garde-fous bloquants, réinjection ---------------------------------------

def test_recapture_reconnue_par_la_cle_de_contenu(rejeu):
    assert "bruts=4 hors_fenetre=0 deja_connus=1 doublons_internes=0 nouveaux=3" in (
        rejeu.etape("prepare-2").sortie)
    alpha = [c for run in (R1, R2) for c in _json(rejeu.donnees, "runs", run, "A.json")["candidats"]
             if c["auteur"] == "Ecole Alpha"]
    assert len(alpha) == 2
    premier, recapture = alpha
    assert premier["url_post"] != recapture["url_post"]  # lien lnkd.in changé
    assert premier["date_rel"] != recapture["date_rel"]  # « 3 j » puis « 1 sem »
    assert cle_contenu("Ecole Alpha", premier["texte"]) == cle_contenu("Ecole Alpha", recapture["texte"])
    a_scorer = _json(rejeu.donnees, "runs", R2, "a_scorer.json")
    assert [c["auteur"] for c in a_scorer] == ["Ecole Epsilon", "Ecole Zeta", "Ecole Eta"]


def test_finaliser_bloque_par_les_garde_fous_puis_corrige(rejeu):
    bloque = rejeu.etape("finaliser-2-bloque")
    assert bloque.code == 2 and "GARDE-FOUS EN ÉCHEC" in bloque.sortie
    for anomalie in ("Ecole Epsilon — téléphone dans un commentaire public",
                     "Ecole Zeta — URL de recherche au lieu d'un permalien",
                     "Ecole Eta — commentaire_scoring vide alors que le score est positif"):
        assert anomalie in bloque.sortie
    corrige = rejeu.etape("finaliser-2")
    assert corrige.code == 0
    assert ("delta=3 ajoutes_master=3 nouveaux_leads=3 master_total=7 leads_total=6 "
            "reinjectees=1") in corrige.sortie


def test_classeur_final(rejeu):
    classeur = os.path.join(rejeu.donnees, "classeurs", f"prospection_{R2}.xlsx")
    assert openpyxl.load_workbook(classeur).sheetnames == [
        "MASTER", f"DELTA_{R2}", "SUIVI_LEADS", f"DELTA_{R1}"]
    master = _onglet(classeur, "MASTER")
    # base du run 1 (Ecole Beta supprimée à la main), Beta réinjectée, puis le run 2 par score
    assert [p["auteur"] for p in master] == [
        "Ecole Alpha", "Ecole Delta", "Ecole Surveillee", "Ecole Beta",
        "Ecole Epsilon", "Ecole Zeta", "Ecole Eta"]
    assert [p["auteur"] for p in _onglet(classeur, f"DELTA_{R2}")] == [
        "Ecole Epsilon", "Ecole Zeta", "Ecole Eta"]
    leads = _onglet(classeur, "SUIVI_LEADS")
    assert [p["organisation"] for p in leads] == [
        "Ecole Alpha", "Ecole Delta", "Ecole Surveillee", "Ecole Epsilon", "Ecole Zeta", "Ecole Eta"]
    assert {p["statut_lead"] for p in leads} == {"À contacter"}
    par_auteur = {p["auteur"]: p for p in master}
    assert par_auteur["Ecole Surveillee"]["commentaire_scoring"].startswith(
        "⚠ organisation EN OBSERVATION (F4)")
    assert "search/results" not in par_auteur["Ecole Zeta"]["url_post"]
    assert "06" not in par_auteur["Ecole Epsilon"]["reponse_commentaire_linkedin"]
    assert par_auteur["Ecole Eta"]["commentaire_scoring"]


def test_les_lignes_ecartees_n_entrent_nulle_part(rejeu):
    classeur = os.path.join(rejeu.donnees, "classeurs", f"prospection_{R2}.xlsx")
    for nom in openpyxl.load_workbook(classeur).sheetnames:
        valeurs = {str(v) for p in _onglet(classeur, nom) for v in p.values()}
        for auteur in ECARTEES:
            assert auteur not in valeurs, (nom, auteur)
    for run in (R1, R2):
        with open(os.path.join(rejeu.donnees, "historique", f"DELTA_{run}.csv"), encoding="utf-8") as fh:
            delta = fh.read()
        for auteur in ECARTEES:
            assert auteur not in delta, (run, auteur)


# --- la commande -------------------------------------------------------------------------------

def test_commande_demo_hors_ligne_et_hors_du_vrai_dossier(tmp_path, monkeypatch, capsys):
    """`demo` crée son propre dossier temporaire : elle ignore `--donnees` et la variable, ne touche
    ni au dossier de données désigné, ni au répertoire courant, et n'ouvre aucune connexion."""
    vrai = tmp_path / "vrai-dossier"
    for s in ("historique", "runs", "classeurs"):
        (vrai / s).mkdir(parents=True)
    (vrai / MARQUEUR).write_text(json.dumps({"version": 1}), encoding="utf-8")
    # une config valide : une démo qui suivrait la variable écrirait vraiment dans ce dossier
    (vrai / "config.yaml").write_text(demo.CONFIG, encoding="utf-8")
    courant = tmp_path / "courant"
    courant.mkdir()
    monkeypatch.chdir(courant)
    monkeypatch.setenv("PROSPECTION_DONNEES", str(vrai))
    temporaire = tmp_path / "temp"
    temporaire.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporaire))

    def interdit(*a, **kw):
        raise AssertionError("accès réseau pendant la démo")

    monkeypatch.setattr(socket, "socket", interdit)
    monkeypatch.setattr(socket, "create_connection", interdit)
    avant_vrai, avant_courant = _arbre(vrai), _arbre(courant)

    try:  # même si la démo plante, le vrai dossier doit rester intact : on le vérifie d'abord
        code = main(["--donnees", str(vrai), "demo"])
    except Exception as exc:  # noqa: BLE001
        code = exc
    assert _arbre(vrai) == avant_vrai
    assert _arbre(courant) == avant_courant
    out = capsys.readouterr().out
    assert code == 0 and f"{len(GARDES)}/{len(GARDES)} garde-fous vus" in out
    crees = list(temporaire.iterdir())
    assert len(crees) == 1 and str(crees[0]) in out
    assert (crees[0] / "donnees" / "classeurs" / f"prospection_{R2}.xlsx").exists()
