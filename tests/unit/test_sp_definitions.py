"""Définitions canoniques des SP (#134, ADR-0005 §3) : format accepté par
`datahub properties upsert`, et commande `dh-healthdcat properties`. Le contrat avec
le reader est vérifié par test_sp_reader.py et test_sp_to_pivot.py."""

from __future__ import annotations

from pathlib import Path

import yaml
from datahub.api.entities.structuredproperties.structuredproperties import StructuredProperties
from typer.testing import CliRunner

import dh_healthdcat.cli as cli_module
from dh_healthdcat import sp, sp_definitions
from dh_healthdcat.mapping import vocabularies


def test_definitions_file_holds_local_names_only():
    """Le préfixe n'est déclaré que dans sp.py : `write()` l'ajoute."""

    assert sp.SP_PREFIX not in sp_definitions.DEFINITIONS_FILE.read_text(encoding="utf-8")


class TestUpsertFormat:
    def test_written_file_is_accepted_by_datahub_properties_upsert(self, tmp_path):
        """`datahub properties upsert -f` = `from_yaml` puis `generate_mcps` ;
        seule l'émission vers le serveur manque ici."""

        path = sp_definitions.write(tmp_path / "sp.yml")

        parsed = StructuredProperties.from_yaml(str(path))
        assert len(parsed) == len(sp_definitions.definitions())
        assert all(p.generate_mcps() for p in parsed)
        assert {p.fqn for p in parsed} == {
            sp.qualified(d.name) for d in sp_definitions.definitions()
        }

    def test_allowed_values_are_exactly_the_vocabulary_codes(self, tmp_path):
        entries = {
            e["id"]: e for e in yaml.safe_load(sp_definitions.write(tmp_path).read_text("utf-8"))
        }

        for definition in sp_definitions.definitions():
            entry = entries[sp.qualified(definition.name)]
            if definition.vocabulary is None:
                assert "allowed_values" not in entry, definition.name
                continue
            vocabulary = vocabularies.load(definition.vocabulary)
            if not vocabulary.restricts_values_to_codes:
                assert "allowed_values" not in entry, definition.name
                continue
            assert [v["value"] for v in entry["allowed_values"]] == vocabulary.codes

    def test_reference_specification_is_not_restricted(self):
        """Le reader accepte aussi les URI du vocabulaire européen, en plus des codes."""

        definition = sp_definitions.by_name()["referenceSpecification"]

        assert definition.vocabulary == "ReferenceSpecification"
        assert "allowed_values" not in sp_definitions.to_upsert(definition)

    def test_applicable_legislation_is_not_restricted_and_lists_its_codes(self, tmp_path):
        """#293 : DataHub ne peut plus proposer les codes, la description les cite."""

        entries = yaml.safe_load(sp_definitions.write(tmp_path).read_text("utf-8"))
        [entry] = [e for e in entries if e["id"] == "healthdcatap.applicableLegislation"]

        assert "allowed_values" not in entry
        for expected in (*vocabularies.load("ApplicableRegulations").codes, "URI absolue"):
            assert expected in entry["description"]


def test_cli_writes_into_a_directory(tmp_path):
    result = CliRunner().invoke(cli_module.app, ["properties", "--output", str(tmp_path)])

    assert result.exit_code == 0, result.output
    written = tmp_path / sp_definitions.DEFAULT_FILE_NAME
    assert written.is_file()
    assert f"{len(sp_definitions.definitions())} définitions écrites" in result.output
    assert "datahub properties upsert -f" in result.output


class TestMigrationGuide:
    """Guide 0.3.0 (#140) : la table de correspondance est vérifiée contre les
    définitions canoniques, et l'erreur de l'ancien préfixe y renvoie."""

    # Définies en 0.3.0, retirées depuis : le guide garde leur ligne.
    REMOVED_SINCE = frozenset({"trustedDataHolder"})  # #222
    # Le guide garde leurs types d'entités de la 0.3.0, réduits par #258.
    ON_DATASET_UNTIL_258 = frozenset({"license", "referenceSpecification"})
    GUIDE = Path(__file__).parents[2] / "docs" / "migration-0.3.0.md"

    def test_error_message_points_to_the_guide(self):
        assert self.GUIDE.is_file()
        assert sp.MIGRATION_GUIDE.endswith("/blob/main/docs/migration-0.3.0.md")

    def test_correspondence_table_matches_the_definitions(self):
        rows = [
            [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
            for line in self.GUIDE.read_text(encoding="utf-8").splitlines()
            if line.startswith(f"| `{sp.LEGACY_PREFIX}")
        ]
        expected = [
            [
                sp.LEGACY_PREFIX + d.name,
                sp.qualified(d.name),
                d.type,
                d.cardinality,
                ", ".join(
                    ("dataset", *d.entity_types)
                    if d.name in self.ON_DATASET_UNTIL_258
                    else d.entity_types
                ),
            ]
            for d in sp_definitions.definitions()
        ]
        removed = {sp.LEGACY_PREFIX + name for name in self.REMOVED_SINCE}
        assert removed <= {row[0] for row in rows}
        assert [row for row in rows if row[0] not in removed] == expected
