import pytest
from fastapi.testclient import TestClient

from pantherclip import config, server

client = TestClient(server.app, base_url="http://127.0.0.1")


def test_configuration_et_cle_jamais_renvoyee():
    r = client.put("/api/settings", json={"anthropic_api_key": "sk-secret", "clip": {"template": "impact", "caption_color": "rouge"}})
    assert r.status_code == 200 and "sk-secret" not in r.text and r.json()["has_key"]
    s = client.get("/api/config").json()["settings"]
    assert s["clip"]["template"] == "impact" and s["clip"]["caption_color"] is None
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
