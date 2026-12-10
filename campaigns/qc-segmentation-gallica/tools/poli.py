"""Client HTTP poli pour gallica.bnf.fr depuis le réseau interne.

Une requête à la fois, un délai fixe entre deux requêtes, reprise espacée sur
429 / 5xx. Depuis la VM, gallica.bnf.fr résout vers l'infrastructure interne
(pas de Cloudflare) : ce délai protège le Médiateur « back office », partagé
avec l'alimentation du cache et la fouille d'images.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request

BASE = "https://gallica.bnf.fr"
AGENT = "cinoc-qc-segmentation-pilote (BnF, usage interne)"


class Poli:
    def __init__(self, delai: float = 1.0, essais: int = 4) -> None:
        self.delai = delai
        self.essais = essais
        self._dernier = 0.0
        self.compte = 0
        self.essais_derniere = 0

    def get(self, url: str, timeout: float = 15) -> tuple[int, bytes, float]:
        """Renvoie (statut HTTP, corps, durée en secondes) ; 0 si réseau en échec."""
        statut, corps, duree = 0, b"", 0.0
        for essai in range(self.essais):
            self.essais_derniere = essai + 1
            reprise = ""
            attente = self.delai - (time.monotonic() - self._dernier)
            if attente > 0:
                time.sleep(attente)
            t0 = time.monotonic()
            req = urllib.request.Request(url, headers={"User-Agent": AGENT})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    statut, corps = r.status, r.read()
            except urllib.error.HTTPError as e:
                statut, corps = e.code, e.read()
                reprise = e.headers.get("Retry-After", "")
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                statut, corps = 0, b""
            self._dernier = time.monotonic()
            duree = self._dernier - t0
            self.compte += 1
            if statut == 429:  # limite de débit du serveur : on attend qu'elle se lève
                time.sleep(float(reprise) if reprise.isdigit() else 90)
                continue
            if statut in (502, 503, 504) or statut == 0:
                time.sleep(min(120, 5 * 2**essai))
                continue
            break
        return statut, corps, duree
