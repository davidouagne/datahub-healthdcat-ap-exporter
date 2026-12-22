"""Résolution des vocabulaires contrôlés : succès et échec explicite (pas de
repli silencieux façon "NA"@en — voir mapping/vocabularies.py)."""

from __future__ import annotations

import pytest
import yaml

from dh_healthdcat import sp_definitions
from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.model import IssueReport, ValidationIssue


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
    report = IssueReport("Test", "urn:li:dataProduct:test", issues)
    result = v.resolve_or_warn(
        v.ACCESS_RIGHTS,
        "NOPE",
        report,
        rdf_property="dct:accessRights",
        datahub_field="healthdcatap.accessRights",
    )
    assert result is None
    assert len(issues) == 1
    assert issues[0].datahub_field == "healthdcatap.accessRights"


def test_legal_basis_matches_dpv_gdpr_extension():
    # Clé "eu-gdpr:A9-2-j" : forme exacte stockée par healthdcatap.legalBasis
    # (clés de LegalBasis.yml), pas l'identifiant DPV nu — voir vocab/README.md.
    assert (
        v.load("LegalBasis").resolve("eu-gdpr:A9-2-j")
        == "https://w3id.org/dpv/legal/eu/gdpr#A9-2-j"
    )


def test_coding_system_accepts_the_nine_codes_and_names_them_all():
    # CIP13 et UCD n'ont pas d'URI européenne (#220) : ils restent des codes admis.
    # NFS, ancienne valeur ambiguë, est la NABM (#138).
    assert set(v.CODING_SYSTEM.codes) == {
        "SNOMED-CT", "LOINC", "ICD-10", "ICD-11", "ATC", "CCAM", "NABM", "CIP13", "UCD"
    }  # fmt: skip
    with pytest.raises(v.UnknownVocabularyValueError) as error:
        v.CODING_SYSTEM.resolve("NFS")
    assert {"CIP13", "UCD"} <= set(error.value.valid_codes)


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
    assert {
        code: v.load("HealthCategories").resolve(code)
        for code in v.load("HealthCategories").code_to_uri
    } == {code: f"{EU_AUTHORITY}/healthcategories/{code}" for code in EU_HEALTH_CATEGORIES}


def test_health_themes_resolve_to_the_official_eu_vocabulary():
    # Codes DataHub en minuscules, codes européens en majuscules.
    assert {
        code: v.load("HealthTheme").resolve(code) for code in v.load("HealthTheme").code_to_uri
    } == {code.lower(): f"{EU_AUTHORITY}/health-theme/{code}" for code in EU_HEALTH_THEMES}


def test_dataset_type_labels_are_the_official_ones():
    # Exportés en skos:prefLabel (#231). Libellés lus le 2026-12-22 dans
    # `catalogue/dataset-types.rdf`, publié avec le validateur officiel ; ceux du
    # HDH avaient un autre sens.
    labels = v.DATASET_TYPE.labels_fr
    assert labels["APROF"] == "Profil d’application"  # noqa: RUF001
    assert labels["ATTO_LEX"] == "Tableau ATTO – domaine EUR-Lex"  # noqa: RUF001
    assert labels["HVD"] == "Ensemble de données de forte valeur"


# Termes du DPV PD 2.3 (https://w3id.org/dpv/pd), lus le 2026-12-22. `Death` et `Other`,
# présents dans la source HDH, n'y existent pas.
DPV_PERSONAL_DATA_TERMS = [
    "AccountIdentifier",
    "Age",
    "Authenticating",
    "AuthenticationHistory",
    "BankAccount",
    "Behavioural",
    "BirthDate",
    "BirthPlace",
    "BloodType",
    "Citizenship",
    "Country",
    "CriminalConviction",
    "DNACode",
    "Demographic",
    "DigitalFingerprint",
    "Disability",
    "Domicile",
    "Education",
    "EmailAddress",
    "EmailContent",
    "Emotion",
    "EmploymentHistory",
    "Ethnicity",
    "Family",
    "FamilyStructure",
    "GPSCoordinate",
    "Gender",
    "Genetic",
    "Geographic",
    "Health",
    "HealthHistory",
    "HealthRecord",
    "Height",
    "IPAddress",
    "Identifier",
    "Identifying",
    "IncomeBracket",
    "Job",
    "KnowledgeBelief",
    "MaritalStatus",
    "MedicalHealth",
    "Name",
    "Nationality",
    "OfficialID",
    "Opinion",
    "PINCode",
    "Passport",
    "Password",
    "PerformanceAtWork",
    "PersonalDocuments",
    "PhilosophicalBelief",
    "PhysicalAddress",
    "PhysicalCharacteristic",
    "PhysicalTrait",
    "Picture",
    "Piercing",
    "PoliticalOpinion",
    "Prescription",
    "PrivacyPreference",
    "Religion",
    "ReligiousBelief",
    "Salary",
    "SecretText",
    "Sexual",
    "SkinTone",
    "Tattoo",
    "TelephoneNumber",
    "TradeUnionMembership",
    "Username",
    "VehicalLicenseNumber",
    "Weight",
]


def test_personal_data_resolves_to_existing_dpv_terms_under_the_release_8_prefix():
    # La Release 8 impose `dpv-pd#`, pas `pd#` (#227). `Behavioral` reste le code
    # DataHub ; le DPV écrit `Behavioural`.
    datahub_code_by_dpv_term = {"Behavioural": "Behavioral"}
    assert {
        code: v.load("PersonalData").resolve(code) for code in v.load("PersonalData").codes
    } == {
        datahub_code_by_dpv_term.get(term, term): f"https://w3id.org/dpv/dpv-pd#{term}"
        for term in DPV_PERSONAL_DATA_TERMS
    }


# Libellés HDH qui ne correspondaient pas au terme du DPV (#239), relus le 2026-12-22
# contre les définitions du DPV PD 2.3 (`2.3/pd/pd.ttl`, dépôt w3c/dpv).
CORRECTED_PERSONAL_DATA_LABELS = {
    "Domicile": "Domicile (ex. : région ou pays)",
    "Identifying": "Information identifiante (unique ou presque)",
    "AccountIdentifier": "Identifiant de compte financier",
    "PersonalDocuments": "Documents personnels (ex. : journal intime, carnets)",
    "VehicalLicenseNumber": "Numéro d'immatriculation du véhicule",
    "BirthPlace": "Lieu de naissance",
    "PhysicalAddress": "Adresse physique (ex. : résidence)",
    "OfficialID": "Identifiant ou document officiel (ex. : NIR, carte d'identité)",
    "MedicalHealth": "Santé, état médical ou soins",
    "Sexual": "Sexualité (dont orientation et vie sexuelles)",
    "Gender": "Genre ou sexe",
    "MaritalStatus": "Situation matrimoniale",
    "CriminalConviction": "Condamnation pénale",
}


def test_corrected_personal_data_labels_describe_the_datahub_values():
    # Contrôlés dans la définition à appliquer dans DataHub : un libellé faux y fait
    # choisir une valeur pour une autre. Une resynchronisation HDH ne doit pas les écraser.
    [definition] = [d for d in sp_definitions.definitions() if d.name == "personalData"]
    allowed = sp_definitions.to_upsert(definition)["allowed_values"]
    labels = {entry["value"]: entry["description"] for entry in allowed}
    assert {code: labels[code] for code in CORRECTED_PERSONAL_DATA_LABELS} == (
        CORRECTED_PERSONAL_DATA_LABELS
    )


def test_identifying_is_not_labelled_initials_in_english():
    # Les libellés anglais ne sont pas chargés par `Vocabulary` : lus dans le fichier.
    raw = yaml.safe_load((v.VOCAB_DIR / "PersonalData.yml").read_text(encoding="utf-8"))
    assert raw["PersonalData"]["en"]["Identifying"] == "Identifying"


# Codes de la Release 8, lus le 2026-12-22 dans `catalogue/publisher-type.rdf`, publié
# avec le validateur officiel.
EU_PUBLISHER_TYPES = [
    "administrative-institution",
    "biobank",
    "gov-public-sector-org",
    "health-insurance-company-org",
    "health-technology-manufacturer",
    "healthcare-providers",
    "inpatient-institute",
    "laboratory",
    "mental-health-org",
    "municipality-or-other-area",
    "national-authority",
    "national-cancer-institute",
    "non-gov-org",
    "not-for-profit-org",
    "other-company",
    "other-government-agency",
    "other-public-institute",
    "outpatient-institution",
    "pathology-registry",
    "pharma-company",
    "pharmacy",
    "primary-care-org",
    "private-company",
    "private-health-insurance",
    "private-sector-entities",
    "public-health-institute",
    "public-health-org",
    "public-health-registry",
    "quality-registry",
    "regional-authority",
    "research-academic-org",
    "research-infra",
    "research-institute-org",
    "software-manufacturer",
    "stat-agency",
    "university",
]
# Codes DataHub antérieurs, gardés : DataHub refuse de retirer une valeur autorisée (#238).
LEGACY_PUBLISHER_TYPES = {
    "National Statistics Institute": "stat-agency",
    "Registry": "public-health-registry",
    "National Public Health Institute": "public-health-institute",
    "Biobank": "biobank",
    "Research Institution": "research-institute-org",
    "Hospital or Healthcare System": "healthcare-providers",
    "Government Health Department": "national-authority",
    "Non-Governmental Organizations": "non-gov-org",
    "Pharmaceutical and Biotechnology Company": "pharma-company",
    "International Health Organization": "public-health-org",
    "Health Insurance Company": "health-insurance-company-org",
}


def test_publisher_types_resolve_to_the_official_eu_vocabulary():
    others = set(EU_PUBLISHER_TYPES) - set(LEGACY_PUBLISHER_TYPES.values())
    expected = LEGACY_PUBLISHER_TYPES | {code: code for code in others}

    assert {
        code: v.load("PublisherType").resolve(code) for code in v.load("PublisherType").codes
    } == {code: f"{EU_AUTHORITY}/publisher-type/{eu_code}" for code, eu_code in expected.items()}
    assert set(v.load("PublisherType").labels_fr) == set(expected)
