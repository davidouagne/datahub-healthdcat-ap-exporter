"""reader/urns.py : ce que le reader et la sélection savent d'un URN (#268)."""

from __future__ import annotations

import pytest

from dh_healthdcat.reader import urns


@pytest.mark.parametrize(
    ("urn", "expected"),
    [
        ("urn:li:dataProduct:venues", "venues"),
        ("urn:li:dataProduct:cardio:venues", "cardio:venues"),
        ("urn:li:dataProduct:urn:li:dataProduct:venues", "urn:li:dataProduct:venues"),
    ],
)
def test_data_product_id_is_everything_after_the_entity_type(urn, expected):
    assert urns.data_product_id(urn) == expected


def test_data_product_id_refuses_another_entity():
    with pytest.raises(ValueError, match="URN de DataProduct attendu"):
        urns.data_product_id("urn:li:tag:venues")


@pytest.mark.parametrize(
    ("urn", "expected"),
    [
        ("urn:li:dataset:(urn:li:dataPlatform:s3,Patient.ndjson,PROD)", "Patient.ndjson"),
        ("urn:li:dataset:(urn:li:dataPlatform:s3,a:b/Patient.csv,PROD)", "a:b/Patient.csv"),
    ],
)
def test_dataset_name_keeps_the_file_extension(urn, expected):
    assert urns.dataset_name(urn) == expected


@pytest.mark.parametrize(
    ("urn", "expected"),
    [
        ("urn:li:tag:dcat:sample", True),
        ("urn:li:tag:sample", False),
        ("urn:li:tag:aphp:dcat:sample", False),
    ],
)
def test_only_the_whole_tag_name_marks_a_sample(urn, expected):
    assert urns.is_sample_tag(urn) is expected
