"""Tests de la configuration, du décodage et du client LLM, sans réseau."""

import json
import urllib.error
from io import BytesIO

import pytest

from chrysalide.llm import (
    LlmConfig,
    LlmError,
    OpenAiCompatibleClient,
    extract_message_content,
    llm_environ,
)


def test_env_lit_les_cles_du_llm_et_le_terminal_est_prioritaire(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_text(
        "\n# commentaire\nAUTRE=1\n"
        'CHRYSALIDE_LLM_URL = "http://localhost:11434/v1"\n'
        "CHRYSALIDE_LLM_MODEL='modele-fichier'\n"
        "CHRYSALIDE_LLM_API_KEY=\n",
        encoding="utf-8-sig",
    )
    environ = llm_environ(path, {"CHRYSALIDE_LLM_MODEL": "modele-terminal"})
    assert environ == {
        "CHRYSALIDE_LLM_URL": "http://localhost:11434/v1",
        "CHRYSALIDE_LLM_MODEL": "modele-terminal",
        "CHRYSALIDE_LLM_API_KEY": "",
    }


def test_env_absent_renvoie_l_environnement(tmp_path) -> None:
    assert llm_environ(tmp_path / ".env", {"A": "1"}) == {"A": "1"}


@pytest.mark.parametrize(
    "line", ["CHRYSALIDE_LLM_API_KEY secret", 'CHRYSALIDE_LLM_API_KEY="secret', "CHRYSALIDE_LLM_A B=secret"]
)
def test_env_ligne_invalide_sans_afficher_la_valeur(tmp_path, line: str) -> None:
    path = tmp_path / ".env"
    path.write_text(f"AUTRE=1\n{line}\n", encoding="utf-8")
    with pytest.raises(LlmError, match="ligne 2") as error:
        llm_environ(path, {})
    assert "secret" not in str(error.value)


def test_env_illisible_sans_afficher_le_contenu(tmp_path) -> None:
    path = tmp_path / ".env"
    path.write_bytes(b"CHRYSALIDE_LLM_API_KEY=secret\xff\n")
    with pytest.raises(LlmError, match="illisible") as error:
        llm_environ(path, {})
    assert "secret" not in str(error.value) and "xff" not in str(error.value)


def test_from_env_retourne_none_sans_configuration():
    assert LlmConfig.from_env({}) is None
    assert LlmConfig.from_env({"CHRYSALIDE_LLM_URL": "http://localhost:11434/v1"}) is None
    assert LlmConfig.from_env({"CHRYSALIDE_LLM_MODEL": "llama3"}) is None


def test_from_env_lit_les_variables():
    config = LlmConfig.from_env(
        {
            "CHRYSALIDE_LLM_URL": "http://localhost:11434/v1",
            "CHRYSALIDE_LLM_MODEL": "llama3",
            "CHRYSALIDE_LLM_API_KEY": "secret",
            "CHRYSALIDE_LLM_TIMEOUT": "90",
        }
    )
    assert config == LlmConfig(
        url="http://localhost:11434/v1", model="llama3", api_key="secret", timeout=90.0
    )


def test_la_cle_api_est_absente_du_repr():
    config = LlmConfig.from_env(
        {
            "CHRYSALIDE_LLM_URL": "http://localhost:11434/v1",
            "CHRYSALIDE_LLM_MODEL": "llama3",
            "CHRYSALIDE_LLM_API_KEY": "secret",
        }
    )
    assert "secret" not in repr(config)


def test_from_env_timeout_par_defaut():
    config = LlmConfig.from_env(
        {"CHRYSALIDE_LLM_URL": "http://localhost/v1", "CHRYSALIDE_LLM_MODEL": "m"}
    )
    assert config.timeout == 30.0
    assert config.api_key is None


@pytest.mark.parametrize("value", ["abc", "-5", "0"])
def test_from_env_rejette_un_timeout_invalide(value):
    with pytest.raises(LlmError):
        LlmConfig.from_env(
            {
                "CHRYSALIDE_LLM_URL": "http://localhost/v1",
                "CHRYSALIDE_LLM_MODEL": "m",
                "CHRYSALIDE_LLM_TIMEOUT": value,
            }
        )


@pytest.mark.parametrize("value", ["chaud", "-0.1", "2.1", "nan"])
def test_from_env_rejette_une_temperature_invalide(value: str) -> None:
    with pytest.raises(LlmError, match="CHRYSALIDE_LLM_TEMPERATURE.*0 à 2.*aucune"):
        LlmConfig.from_env(
            {
                "CHRYSALIDE_LLM_URL": "http://127.0.0.1/v1",
                "CHRYSALIDE_LLM_MODEL": "m",
                "CHRYSALIDE_LLM_TEMPERATURE": value,
            }
        )


@pytest.mark.parametrize("url", ["file:///tmp/reponses.json", "ftp://serveur/v1"])
def test_from_env_rejette_les_schemas_non_http(url):
    with pytest.raises(LlmError):
        LlmConfig.from_env({"CHRYSALIDE_LLM_URL": url, "CHRYSALIDE_LLM_MODEL": "m"})


def test_from_env_rejette_une_cle_sur_http_distant():
    with pytest.raises(LlmError):
        LlmConfig.from_env(
            {
                "CHRYSALIDE_LLM_URL": "http://serveur.example/v1",
                "CHRYSALIDE_LLM_MODEL": "m",
                "CHRYSALIDE_LLM_API_KEY": "secret",
            }
        )


def test_le_constructeur_rejette_un_schema_non_http():
    with pytest.raises(LlmError):
        LlmConfig(url="file:///x", model="m")


def test_extract_message_content_payload_valide():
    payload = {"choices": [{"message": {"content": "bonjour"}}]}
    assert extract_message_content(payload) == "bonjour"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {}}]},
        {"choices": [{"message": {"content": 3}}]},
        "texte",
        None,
    ],
)
def test_extract_message_content_payload_invalide(payload):
    with pytest.raises(LlmError):
        extract_message_content(payload)


@pytest.mark.parametrize("content", ["", "  \n"])
def test_extract_message_content_vide_suggere_reasoning_effort(content):
    with pytest.raises(LlmError, match="CHRYSALIDE_LLM_REASONING_EFFORT=none"):
        extract_message_content({"choices": [{"message": {"content": content}}]})

class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture
def capture(monkeypatch):
    calls = {}

    def fake_urlopen(request, timeout=None):
        calls["request"] = request
        calls["timeout"] = timeout
        return _FakeResponse({"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    return calls


def test_complete_construit_la_requete(capture):
    config = LlmConfig(url="http://localhost:11434/v1", model="llama3", api_key="secret")
    assert OpenAiCompatibleClient(config).complete("question") == "ok"
    request = capture["request"]
    assert request.full_url == "http://localhost:11434/v1/chat/completions"
    body = json.loads(request.data.decode("utf-8"))
    assert body["model"] == "llama3"
    assert body["temperature"] == 0
    assert body["messages"] == [{"role": "user", "content": "question"}]
    assert request.get_header("Authorization") == "Bearer secret"
    assert capture["timeout"] == 30.0
    assert "reasoning_effort" not in body


@pytest.mark.parametrize(
    ("value", "expected"), [(None, 0), ("", 0), ("0", 0), ("0.7", 0.7), ("2", 2), ("aucune", None)]
)
def test_complete_applique_la_temperature_de_l_environnement(
    capture, value: str | None, expected: float | None
) -> None:
    environ = {
        "CHRYSALIDE_LLM_URL": "http://127.0.0.1:11434/v1",
        "CHRYSALIDE_LLM_MODEL": "m",
    }
    if value is not None:
        environ["CHRYSALIDE_LLM_TEMPERATURE"] = value
    config = LlmConfig.from_env(environ)
    assert config is not None
    OpenAiCompatibleClient(config).complete("q")
    body = json.loads(capture["request"].data)
    if expected is None:
        assert "temperature" not in body
    else:
        assert body["temperature"] == expected


def test_complete_envoie_reasoning_effort_quand_la_variable_est_definie(capture):
    config = LlmConfig.from_env(
        {
            "CHRYSALIDE_LLM_URL": "http://localhost:11434/v1",
            "CHRYSALIDE_LLM_MODEL": "m",
            "CHRYSALIDE_LLM_REASONING_EFFORT": "none",
        }
    )
    OpenAiCompatibleClient(config).complete("q")
    body = json.loads(capture["request"].data.decode("utf-8"))
    assert body["reasoning_effort"] == "none"


def test_complete_gere_l_url_avec_slash_final(capture):
    config = LlmConfig(url="http://localhost:11434/v1/", model="m")
    OpenAiCompatibleClient(config).complete("q")
    assert capture["request"].full_url == "http://localhost:11434/v1/chat/completions"


def test_complete_sans_cle_n_envoie_pas_d_autorisation(capture):
    config = LlmConfig(url="http://localhost:11434/v1", model="m")
    OpenAiCompatibleClient(config).complete("q")
    assert capture["request"].get_header("Authorization") is None


def test_complete_convertit_urlerror_en_llmerror(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise urllib.error.URLError("connexion refusée")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = OpenAiCompatibleClient(LlmConfig(url="http://localhost:1/v1", model="m"))
    with pytest.raises(LlmError, match="impossible"):
        client.complete("q")


@pytest.mark.parametrize(
    ("code", "reason"), [(400, "Bad Request : cle-factice"), (401, "Unauthorized")]
)
def test_complete_signale_l_erreur_http_sans_divulguer_le_corps(
    monkeypatch, code: int, reason: str
) -> None:
    def fake_urlopen(request, timeout=None) -> None:
        raise urllib.error.HTTPError(
            request.full_url, code, reason, None, BytesIO(b"corps prive")
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    config = LlmConfig(url="http://127.0.0.1/v1", model="m", api_key="cle-factice")
    with pytest.raises(LlmError) as error:
        OpenAiCompatibleClient(config).complete("q")
    message = str(error.value)
    if code == 400:
        assert "HTTP 400" in message
        assert "CHRYSALIDE_LLM_TEMPERATURE=aucune" in message
    else:
        assert message == "Appel au serveur LLM impossible : Unauthorized"
    assert "corps prive" not in message
    assert "cle-factice" not in message


def test_complete_signale_le_depassement_de_delai(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise TimeoutError

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = OpenAiCompatibleClient(LlmConfig(url="http://localhost:1/v1", model="m"))
    with pytest.raises(LlmError, match="dépassé"):
        client.complete("q")


def test_complete_convertit_une_coupure_reseau_en_llmerror(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise ConnectionResetError("connexion coupée pendant la lecture")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = OpenAiCompatibleClient(LlmConfig(url="http://localhost:1/v1", model="m"))
    with pytest.raises(LlmError, match="impossible"):
        client.complete("q")


def test_urlerror_enveloppant_un_timeout_donne_le_message_de_delai(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise urllib.error.URLError(TimeoutError())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = OpenAiCompatibleClient(LlmConfig(url="http://localhost:1/v1", model="m"))
    with pytest.raises(LlmError, match="dépassé"):
        client.complete("q")
