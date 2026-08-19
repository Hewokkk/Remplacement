"""Sonde de santé : test unitaire sans base de données (RequestFactory)."""

from django.test import RequestFactory

from apps.core.views import healthz


def test_healthz_repond_ok() -> None:
    requete = RequestFactory().get("/healthz")

    reponse = healthz(requete)

    assert reponse.status_code == 200
    assert reponse.headers["Content-Type"] == "application/json"
    assert reponse.content == b'{"status": "ok"}'
