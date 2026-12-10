from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    map_style_url: str
    flow_default_start_year: int
    district_simplify_tolerance: float
    mix_compare_years: int
    map_bounds_padding: float
    rate_min_base: int


class CollectSettings(BaseSettings):
    seoul_api_url: str
    seoul_api_key: str
    seoul_api_page_size: int
    seoul_api_max_rows: int | None = None
    license_services: str
    source_srid: int
    succession_max_gap_days: int

    @property
    def services(self) -> list[str]:
        return [s.strip() for s in self.license_services.split(",") if s.strip()]


class MetricSettings(BaseSettings):
    metric_start_year: int
    stage_min_open: int
    stage_min_closed: int
    bulk_close_min: int


class DistrictSettings(BaseSettings):
    trdar_srid: int


class GridSettings(BaseSettings):
    h3_resolutions: str

    @property
    def resolutions(self) -> list[int]:
        return [int(r) for r in self.h3_resolutions.split(",") if r.strip()]


class RegionSettings(BaseSettings):
    region_sido_cd: str


settings = Settings()
