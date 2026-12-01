from unittest.mock import MagicMock

import pytest
from neo4j.exceptions import ServiceUnavailable
from pydantic import ValidationError

from backend.errors import ApiError
from backend.schemas import SongInput
from backend.services.catalog import create, identity, synchronize


def payload():
    return {"title": " Mi canción ", "editorial": {"credits": [{"name": "Artista", "role": "artista"}]}}


def test_identity_normalizes_unicode_spaces_case_and_artist_order():
    one = payload()
    two = {"title": "ＭＩ   CANCIÓN", "editorial": {"credits": [
        {"name": "ARTISTA", "role": "ARTISTA"}, {"name": "artista", "role": "artista"}]}}
    assert identity(one) == identity(two)
    two["editorial"]["credits"][0]["name"] = "Otro"
    assert identity(one) != identity(two)


@pytest.mark.parametrize("patch", [
    {"title": " "}, {"title": "x" * 161}, {"songId": "c-user"},
    {"editorial": {"credits": []}},
    {"editorial": {"credits": [{"name": " ", "role": "artista"}]}},
    {"editorial": {"credits": [{"name": "x", "role": "artista"}], "notes": [{"text": "x", "source": " "}]}},
])
def test_invalid_input(patch):
    with pytest.raises(ValidationError):
        SongInput(**{**payload(), **patch})


def test_artist_required():
    with pytest.raises(ApiError) as error:
        identity({"title": "x", "editorial": {"credits": [{"name": "x", "role": "compositor"}]}})
    assert error.value.status == 422


@pytest.mark.parametrize("failure", ["touch", "insert_song", "ensure_song", "complete", None])
def test_each_partial_failure_can_be_retried_without_deletion(failure):
    cat, graph, reg = MagicMock(), MagicMock(), MagicMock()
    record = {"_id": "identity", "songId": "c-test", "payload": payload(), "status": "pending"}
    target = {"touch": reg.touch, "insert_song": cat.insert_song,
              "ensure_song": graph.ensure_song, "complete": reg.complete}
    if failure:
        target[failure].side_effect = ServiceUnavailable("outage")
        assert not synchronize(record, cat, graph, reg)
        target[failure].side_effect = None
    assert synchronize(record, cat, graph, reg)
    cat.delete_song.assert_not_called()
    graph.ensure_profile.assert_not_called()


def test_legacy_duplicate_rejected_and_optional_empty_notes_omitted():
    cat, graph, reg = MagicMock(), MagicMock(), MagicMock()
    reg.find_request.return_value = None
    cat.identity_documents.return_value = [payload()]
    with pytest.raises(ApiError) as error:
        create(SongInput(**payload()), "key", cat, graph, reg)
    assert error.value.status == 409
    reg.reserve.assert_not_called()
    cat.identity_documents.return_value = []
    reg.reserve.return_value = ({"_id": "i", "songId": "c-test", "payload": payload(), "status": "pending"}, True)
    result, status = create(SongInput(**payload()), "key", cat, graph, reg)
    assert status == 201 and result.status == "ready"
    assert "notes" not in reg.reserve.call_args.args[2]["editorial"]
