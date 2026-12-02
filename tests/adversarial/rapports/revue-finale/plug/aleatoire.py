"""Remplace le profil déterministe par un profil aléatoire (graines variées)."""
import os
from hypothesis import HealthCheck, settings
import tests.adversarial._hypothese as h
h.DETERMINISTE = settings(derandomize=False, database=None, deadline=None,
                          max_examples=int(os.environ.get("N_EX", "60")),
                          suppress_health_check=list(HealthCheck), print_blob=True)
