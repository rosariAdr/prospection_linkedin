"""Garde : `scripts/harvester.js` est du JavaScript valide.

Le harvester est collé tel quel dans la page LinkedIn (AGENTS §7) : une erreur de syntaxe ne se
voit qu'au moment du run. Il s'est déjà terminé par des restes de bloc Markdown qui le rendaient
invalide (CHANGELOG). `node --check` le compile sans l'exécuter. Sans `node`, le test est sauté.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

HARVESTER = Path(__file__).resolve().parent.parent / "scripts" / "harvester.js"


def test_harvester_syntaxe_valide():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node absent : syntaxe du harvester non contrôlée")
    sortie = subprocess.run(
        [node, "--check", str(HARVESTER)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert sortie.returncode == 0, sortie.stderr
