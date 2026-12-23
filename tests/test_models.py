import pytest
from pydantic import ValidationError

from rokey_p2.domain.models import AssetRef, BoundingBox


def test_asset_source_uri_is_excluded_from_serialization() -> None:
    value = AssetRef(
        asset_id="sample",
        sha256="0" * 64,
        media_type="image",
        source_uri="file:///private/raw.png",
    )

    assert "source_uri" not in value.model_dump()
    assert "private" not in value.model_dump_json()


def test_invalid_sha_is_rejected() -> None:
    with pytest.raises(ValidationError):
        AssetRef(
            asset_id="sample",
            sha256="not-a-sha",
            media_type="image",
            source_uri="memory://sample",
        )


def test_bounding_box_is_normalized() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x=1.1, y=0.0, width=0.2, height=0.2)
