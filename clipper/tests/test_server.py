import os

import pytest
from fastapi.testclient import TestClient

from pantherclip import analyze, config, server

client = TestClient(server.app, base_url="http://127.0.0.1")


@pytest.fixture
def module_claude(monkeypatch):
    """Comme si le module d'accès à Claude se chargeait, même là où Windows le bloque."""
    monkeypatch.setattr(analyze, "claude_problem", lambda: "")


def test_module_claude_bloque_l_outil_marche_quand_meme(monkeypatch):
    monkeypatch.setattr(analyze, "claude_problem", lambda: "Windows bloque un composant.")
    client.put("/api/settings", json={"anthropic_api_key": "sk-secret"})
    r = client.get("/api/config")
    assert r.status_code == 200 and r.json()["settings"]["claude"] is False and r.json()["settings"]["claude_problem"].startswith("Windows")


def test_configuration_et_cle_jamais_renvoyee(module_claude):
    r = client.put("/api/settings", json={"anthropic_api_key": "sk-secret", "clip": {"template": "impact", "caption_color": "rouge"}})
    assert r.status_code == 200 and "sk-secret" not in r.text and r.json()["has_key"]
    s = client.get("/api/config").json()["settings"]
    assert s["clip"]["template"] == "impact" and s["clip"]["caption_color"] is None
    if os.name == "posix":  # Windows n'a pas ces droits : le fichier y est protégé par le dossier de l'utilisateur
        assert config.SETTINGS_FILE.stat().st_mode & 0o077 == 0


def test_acces_exterieur_refuse():
    assert client.get("/api/config", headers={"host": "exemple.com"}).status_code == 400
    assert client.post("/api/projects", json={}, headers={"origin": "https://exemple.com"}).status_code == 403


@pytest.mark.parametrize("body", [{}, {"path": "/nexiste/pas.mp4"}, {"url": "file:///etc/passwd"}, {"upload": "../../etc"}])
def test_imports_invalides(body):
    r = client.post("/api/projects", json=body)
    assert r.status_code == 400 and r.json()["detail"]


def test_introuvable_et_format():
    assert client.get("/api/projects/inconnu1").status_code == 404
    assert client.put("/api/uploads?name=a.exe", content=b"x").status_code == 400


def test_modele_anime():
    r = client.get("/api/templates/karaoke.webp")
    assert r.status_code == 200 and r.content[:4] == b"RIFF"


def test_consignes_enregistrees_et_refaites(monkeypatch, tmp_path):
    monkeypatch.setattr(server.store, "enqueue", lambda *a: None)  # pas de traitement réel
    (tmp_path / "v.mp4").write_bytes(b"x")
    p = client.post("/api/projects", json={"path": str(tmp_path / "v.mp4"), "opts": {"brief": " Pas d'emojis " + "x" * 9000}}).json()
    assert p["opts"]["brief"].startswith("Pas d'emojis") and len(p["opts"]["brief"]) == server.BRIEF_MAX
    url = f"/api/projects/{p['id']}/brief"
    assert client.post(url, json={"brief": "a"}).status_code == 400  # traitement en cours
    server.store.projects[p["id"]]["status"] = "ready"
    r = client.post(url, json={"brief": "", "engine": "local"}).json()
    assert r["opts"]["brief"] == "" and r["opts"]["engine"] == "local" and r["status"] == "queued" and r["plan"] is None
    client.delete(f"/api/projects/{p['id']}")
