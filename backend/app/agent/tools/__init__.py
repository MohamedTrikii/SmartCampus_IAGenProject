"""Outils déclarés dans le registre de l'agent (SA-67).

Un module par domaine ; l'importer ici suffit à rendre ses outils disponibles. Prévu pendant le Sprint 2 :
  - catalogue.py     : établissements (ici), formations et frais (SA-65)
  - orientation.py   : évaluation du profil selon les règles des responsables (SA-66)
  - documents.py     : recherche dans les documents officiels, RAG (SA-53 / SA-54)
  - demarches.py     : préinscription et rendez-vous, catégorie « action » (SA-74 / SA-75 / SA-76)
"""
from app.agent.registry import REGISTRY
from app.agent.tools import catalogue, interview, orientation  # noqa: F401  (enregistre les outils)
from app.agent.tools import catalogue, demarches, interview, orientation  # noqa: F401
__all__ = ["REGISTRY"]
