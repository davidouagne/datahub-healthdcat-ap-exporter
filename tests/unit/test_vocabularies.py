"""Résolution des vocabulaires contrôlés : succès et échec explicite (pas de
repli silencieux façon "NA"@en — voir mapping/vocabularies.py)."""

from __future__ import annotations

import pytest

from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.model import ValidationIssue


def test_resolve_known_code():
    assert (
        v.ACCESS_RIGHTS.resolve("PUBLIC")
        == "http://publications.europa.eu/resource/authority/access-right/PUBLIC"
    )


def test_resolve_unknown_code_raises():
    with pytest.raises(v.UnknownVocabularyValueError):
        v.ACCESS_RIGHTS.resolve("NOPE")


def test_resolve_or_warn_degrades_gracefully():
    issues: list[ValidationIssue] = []
    result = v.resolve_or_warn(
        v.ACCESS_RIGHTS,
        "NOPE",
        dataset_name="Test",
        dataset_urn="urn:li:dataProduct:test",
        datahub_field="healthdcatap.accessRights",
        issues=issues,
    )
    assert result is None
    assert len(issues) == 1
    assert issues[0].datahub_field == "healthdcatap.accessRights"


def test_legal_basis_matches_dpv_gdpr_extension():
    # Clé "eu-gdpr:A9-2-j" : forme exacte stockée par healthdcatap.legalBasis
    # (assets.yml), pas l'identifiant DPV nu — voir vocab/README.md.
    assert v.LEGAL_BASIS.resolve("eu-gdpr:A9-2-j") == "https://w3id.org/dpv/legal/eu/gdpr#A9-2-j"


def test_reference_specification_maps_standards_to_canonical_uris():
    # Vocabulaire d'auteur (pas vendu du HDH) — URIs canoniques vérifiées le
    # 2026-08-28 contre les sources primaires (voir docs/research/
    # reference-specification-uris.md). OSIRIS n'y figure pas : il retombe sur
    # urn:aphp:conformsTo:OSIRIS côté reader.
    assert v.REFERENCE_SPECIFICATION.resolve("HL7-FHIR-R4") == "http://hl7.org/fhir/4.0.1"
    assert (
        v.REFERENCE_SPECIFICATION.resolve("OMOP-CDM-5.4")
        == "https://ohdsi.github.io/CommonDataModel/cdm54.html"
    )
    assert v.REFERENCE_SPECIFICATION.resolve("HL7v2") == "urn:hl7-org:v2xml"
    with pytest.raises(v.UnknownVocabularyValueError):
        v.REFERENCE_SPECIFICATION.resolve("OSIRIS")


def test_coding_system_maps_french_nomenclatures_to_ans_smt_uris():
    # CodeSystem.url du Serveur Multi-Terminologies de l'ANS, vérifiées le
    # 2026-10-29 (docs/research/coding-system-uris.md). CIP13 et UCD partagent
    # l'URI du référentiel CIP/UCD ; l'ancienne valeur ambiguë NFS est la NABM.
    assert v.CODING_SYSTEM.resolve("CCAM") == "https://smt.esante.gouv.fr/terminologie-ccam"
    assert v.CODING_SYSTEM.resolve("CIP13") == "https://smt.esante.gouv.fr/terminologie-cip_ucd"
    assert v.CODING_SYSTEM.resolve("UCD") == "https://smt.esante.gouv.fr/terminologie-cip_ucd"
    assert v.CODING_SYSTEM.resolve("NABM") == "https://smt.esante.gouv.fr/terminologie-nabm"
    with pytest.raises(v.UnknownVocabularyValueError):
        v.CODING_SYSTEM.resolve("NFS")
    assert not any("aphp.fr" in uri for uri in v.CODING_SYSTEM.code_to_uri.values())


# Listes de la Release 8, lues le 2026-12-22 dans les fichiers publiés avec le
# validateur officiel (`catalogue/healthcategories.rdf`, `catalogue/health-theme.rdf`).
EU_AUTHORITY = "https://hdeu-dcat.data.health.europa.eu/resource/authority"
EU_HEALTH_CATEGORIES = [
    "DIOH",
    "EHCT",
    "EHRS",
    "EINS",
    "EMRD",
    "HGPD",
    "HPML",
    "HRAD",
    "IDHP",
    "MRMR",
    "NRPE",
    "PGEH",
    "PHDR",
    "RMMD",
    "RPDG",
    "RQSH",
    "WELA",
]
EU_HEALTH_THEMES = [
    "ANTIMICROBIAL_CONTROL",
    "BLOOD_INFECTIONS",
    "CANCER_DISEASE",
    "CLIMATE_HEALTH",
    "EMERGENCY_SETTINGS",
    "ENTERIC_INFECTIONS",
    "ENVIRONMENTAL_HEALTH",
    "HEALTH_PRODUCTS",
    "HEALTH_SYSTEMS",
    "IMMUNIZATION_DISEASES",
    "INJURY_PREVENTION",
    "LIFECOURSE_HEALTH",
    "MENTAL_HEALTH",
    "NONCOMMUNICABLE_DISEASES",
    "NUTRITION_SECURITY",
    "REPRODUCTIVE_HEALTH",
    "RESPIRATORY_DISEASES",
    "SENSORY_HEALTH",
    "TROPICAL_DISEASES",
    "VECTOR_DISEASES",
]


def test_health_categories_resolve_to_the_official_eu_vocabulary():
    assert {code: v.HEALTH_CATEGORY.resolve(code) for code in v.HEALTH_CATEGORY.code_to_uri} == {
        code: f"{EU_AUTHORITY}/healthcategories/{code}" for code in EU_HEALTH_CATEGORIES
    }


def test_health_themes_resolve_to_the_official_eu_vocabulary():
    # Codes DataHub en minuscules, codes européens en majuscules.
    assert {code: v.HEALTH_THEME.resolve(code) for code in v.HEALTH_THEME.code_to_uri} == {
        code.lower(): f"{EU_AUTHORITY}/health-theme/{code}" for code in EU_HEALTH_THEMES
    }
