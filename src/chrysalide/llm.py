"""Appelle une API compatible OpenAI avec la seule bibliothèque standard.

Le fichier `.env` du dossier courant est facultatif et l'environnement prime.
La clé est masquée dans la représentation de la configuration et n'est pas
affichée dans les erreurs de lecture du fichier. Avec une clé, HTTP n'est
autorisé que pour un hôte de bouclage. Le client n'interprète pas les propositions.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

_DEFAULT_TIMEOUT_SECONDS = 30.0
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class LlmError(RuntimeError):
    """Configuration ou réponse du serveur LLM inutilisable."""


@dataclass(frozen=True)
class LlmConfig:
    """Configuration lue dans l'environnement ; la clé n'est jamais journalisée.

    ``url`` est l'URL de base de l'API, se terminant par ``/v1``
    (exemple : ``http://127.0.0.1:11434/v1`` pour Ollama) ; le client y ajoute
    ``/chat/completions``.
    """

    url: str
    model: str
    api_key: str | None = field(default=None, repr=False)
    timeout: float = _DEFAULT_TIMEOUT_SECONDS
    reasoning_effort: str | None = None
    temperature: float | None = 0

    def __post_init__(self) -> None:
        parts = urllib.parse.urlsplit(self.url)
        if parts.scheme not in {"http", "https"}:
            raise LlmError("CHRYSALIDE_LLM_URL doit utiliser http ou https.")
        if self.api_key and parts.scheme == "http" and parts.hostname not in _LOCAL_HOSTS:
            raise LlmError(
                "CHRYSALIDE_LLM_API_KEY exige https pour un hôte distant : "
                "la clé partirait en clair sur le réseau."
            )

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> LlmConfig | None:
        """Retourne la configuration, ou None si le LLM n'est pas configuré."""
        url = environ.get("CHRYSALIDE_LLM_URL")
        model = environ.get("CHRYSALIDE_LLM_MODEL")
        if not url or not model:
            return None

        raw_timeout = environ.get("CHRYSALIDE_LLM_TIMEOUT")
        if raw_timeout:
            try:
                timeout = float(raw_timeout)
            except ValueError as error:
                raise LlmError(
                    "CHRYSALIDE_LLM_TIMEOUT doit être un nombre de secondes."
                ) from error
            if timeout <= 0:
                raise LlmError("CHRYSALIDE_LLM_TIMEOUT doit être strictement positif.")
        else:
            timeout = _DEFAULT_TIMEOUT_SECONDS

        return cls(
            url=url,
            model=model,
            api_key=environ.get("CHRYSALIDE_LLM_API_KEY"),
            timeout=timeout,
            reasoning_effort=environ.get("CHRYSALIDE_LLM_REASONING_EFFORT") or None,
            temperature=_parse_temperature(environ.get("CHRYSALIDE_LLM_TEMPERATURE")),
        )


def _parse_temperature(value: str | None) -> float | None:
    """Valide la température ; None en retour signifie que le champ est omis."""
    if not value:
        return 0
    if value == "aucune":
        return None

    message = "CHRYSALIDE_LLM_TEMPERATURE doit être un nombre de 0 à 2 ou « aucune »."
    try:
        temperature = float(value)
    except ValueError:
        raise LlmError(message) from None
    if not 0 <= temperature <= 2:
        raise LlmError(message)
    return temperature


def _read_env_file(path: Path) -> dict[str, str]:
    """Lit les affectations `CHRYSALIDE_LLM_` sans interpréter le fichier comme du shell.

    En cas de syntaxe invalide, signale la ligne sans afficher son contenu.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        # Le détail d'une erreur de décodage contient des octets du fichier.
        reason = error.strerror if isinstance(error, OSError) else "encodage UTF-8 attendu"
        raise LlmError(f"Fichier {path} illisible : {reason}.") from None
    values = {}
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line.startswith("CHRYSALIDE_LLM_"):
            continue
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if value[:1] in {'"', "'"}:
            if len(value) < 2 or value[-1] != value[0]:
                separator = ""
            value = value[1:-1]
        if not separator or not key.isidentifier():
            # La valeur n'est jamais affichée : ce peut être une clé d'API.
            raise LlmError(f"{path}, ligne {number} : attendu CHRYSALIDE_LLM_NOM=valeur.")
        values[key] = value
    return values


def llm_environ(
    path: Path = Path(".env"), environ: Mapping[str, str] = os.environ
) -> dict[str, str]:
    """Fusionne le fichier .env du dossier courant et l'environnement, prioritaire."""
    values = _read_env_file(path) if path.exists() else {}
    values.update(environ)
    return values


def extract_message_content(payload: object) -> str:
    """Extrait le texte de la première réponse d'un payload au format OpenAI."""
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise LlmError("Réponse du serveur LLM sans contenu exploitable.") from error
    if not isinstance(content, str):
        raise LlmError("Réponse du serveur LLM sans contenu exploitable.")
    if not content.strip():
        raise LlmError(
            "Réponse vide du LLM : modèle qui raisonne ? "
            "Essayer CHRYSALIDE_LLM_REASONING_EFFORT=none."
        )
    return content


class OpenAiCompatibleClient:
    """Appelle /chat/completions avec une température configurable et un délai borné."""

    def __init__(self, config: LlmConfig) -> None:
        self._config = config

    def complete(self, prompt: str) -> str:
        """Envoie le prompt et retourne le texte de la réponse."""
        fields: dict[str, object] = {
            "model": self._config.model,
            "messages": [{"role": "user", "content": prompt}],
        }
        if self._config.temperature is not None:
            fields["temperature"] = self._config.temperature
        if self._config.reasoning_effort:
            fields["reasoning_effort"] = self._config.reasoning_effort
        body = json.dumps(fields).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self._config.api_key:
            headers["Authorization"] = f"Bearer {self._config.api_key}"
        request = urllib.request.Request(
            self._config.url.rstrip("/") + "/chat/completions",
            data=body,
            headers=headers,
            method="POST",
        )
        timeout_message = f"Délai d'attente de {self._config.timeout:g} s dépassé."
        try:
            with urllib.request.urlopen(request, timeout=self._config.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except TimeoutError as error:
            raise LlmError(timeout_message) from error
        except urllib.error.URLError as error:
            if isinstance(error, urllib.error.HTTPError) and error.code == 400:
                raise LlmError(
                    "Appel au serveur LLM impossible : HTTP 400. "
                    "Essayer CHRYSALIDE_LLM_TEMPERATURE=aucune."
                ) from None
            if isinstance(error.reason, TimeoutError):
                raise LlmError(timeout_message) from error
            raise LlmError(f"Appel au serveur LLM impossible : {error.reason}") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise LlmError("Réponse du serveur LLM illisible.") from error
        except OSError as error:
            raise LlmError(f"Appel au serveur LLM impossible : {error}") from error
        return extract_message_content(payload)
