import geopandas as gpd
import pytest
from shapely.geometry import box

from pipeline import config
from pipeline.fetch import boundaries


def test_study_districts_assigned_by_representative_point():
    adm1 = gpd.GeoDataFrame(
        {"shapeISO": ["IN-PB", "IN-HR", "IN-DL", "IN-CH", "IN-RJ"], "shapeID": list("abcde")},
        geometry=[box(74, 30, 76, 32), box(76, 28, 78, 30), box(77, 28.4, 77.4, 28.9), box(76.7, 30.6, 76.9, 30.8), box(70, 24, 74, 30)],
        crs=config.CRS_STORAGE,
    )
    adm2 = gpd.GeoDataFrame(
        {"shapeName": ["Ludhiana", "Hisar", "Jaipur"], "shapeID": ["d1", "d2", "d3"]},
        geometry=[box(75, 30.5, 76, 31), box(76, 28.5, 76.5, 29.5), box(72, 26, 73, 27)],
        crs=config.CRS_STORAGE,
    )
    states = boundaries.study_states(adm1)
    assert set(states["state"]) == {"Punjab", "Haryana", "Delhi", "Chandigarh"}
    districts = boundaries.study_districts(adm2, states)
    assert districts["district"].tolist() == ["Hisar", "Ludhiana"]
    assert districts["state_iso"].tolist() == ["IN-HR", "IN-PB"]
    assert districts["area_km2"].gt(1000).all()
    assert districts.crs.to_string() == config.CRS_STORAGE


def test_study_states_missing_state_raises():
    adm1 = gpd.GeoDataFrame({"shapeISO": ["IN-PB"], "shapeID": ["a"]}, geometry=[box(74, 30, 76, 32)], crs=config.CRS_STORAGE)
    with pytest.raises(ValueError, match="IN-HR"):
        boundaries.study_states(adm1)
