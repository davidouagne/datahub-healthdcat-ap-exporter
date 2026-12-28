# Relectures réelles du HDH

Paires capturées le 2026-12-28 sur un Catalogue HDH local (commit `fc5149f`) : `*.envoye.ttl`, envoyé par
`POST /ingest/datasets`, et `*.relu.ttl`, rendu ensuite par `GET /turtle/{id}`. Ne pas les corriger à
la main : elles disent ce que fait le HDH, pas ce qu'il devrait faire.

| Paire | Contenu |
|---|---|
| `complet` | toutes les propriétés de l'exporteur, sauf `healthdcatap:hasCodeValues`, que le HDH refuse (#354) |
| `minimal` | sans les propriétés facultatives |
| `distributions` | trois distributions, dont les URL ont des accents et un port par défaut |
| `textes` | guillemets et saut de ligne |
| `cas_limites` | taille 0, formes d'URL, et une même URL comme page d'accueil, accès et site du contact |
| `texte_corrompu` | une description avec `C:\new`, que le HDH relit comme un saut de ligne |
