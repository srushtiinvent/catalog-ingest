import pytest
from pydantic import ValidationError

from catalog_ingest.config import load_config


def write(tmp_path, text):
    p = tmp_path / "sources.toml"
    p.write_text(text)
    return p


def test_loads_sources_and_resolves_paths(tmp_path):
    cfg = load_config(write(tmp_path, """
[settings]
db_path = "x.db"

[sources.shop]
format = "csv"
location = "feeds/shop.csv"
currency = "INR"
[sources.shop.fields]
item_id = "SKU"
name = "Name"
price = "Price"
"""))
    shop = cfg.source("shop")
    assert shop.fields.item_id == "SKU" and shop.price_unit == "major"
    assert cfg.path(cfg.settings.db_path) == tmp_path / "x.db"
    assert cfg.path(shop.location) == tmp_path / "feeds/shop.csv"


def test_typo_in_config_is_an_error(tmp_path):
    with pytest.raises(ValidationError):
        load_config(write(tmp_path, """
[sources.shop]
format = "csv"
location = "a.csv"
max_reject_ration = 0.2
[sources.shop.fields]
item_id = "a"
name = "b"
price = "c"
"""))
