from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    map_style_url: str
    flow_default_start_year: int
    district_simplify_tolerance: float
    mix_compare_years: int
    map_bounds_padding: float
    rate_min_base: int
    survival_years: int
    survival_window_years: int
    survival_min_opened: int
    survival_prior_min_opened: int
    search_limit: int
    # The outlook card: net change over the last OUTLOOK_RECENT_YEARS, close rate over the last OUTLOOK_CLOSE_YEARS.
    outlook_recent_years: int
    outlook_close_years: int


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


class ScheduleSettings(BaseSettings):
    """When the collector container fetches and aggregates again."""

    collect_every_days: int
    collect_hour: int
    collect_tz: str


class MetricSettings(BaseSettings):
    metric_start_year: int
    stage_min_open: int
    stage_min_closed: int
    bulk_close_min: int
    survival_years: int
    survival_min_days: int


class DistrictSettings(BaseSettings):
    trdar_srid: int


class GridSettings(BaseSettings):
    h3_resolutions: str

    @property
    def resolutions(self) -> list[int]:
        return [int(r) for r in self.h3_resolutions.split(",") if r.strip()]


class StorySettings(BaseSettings):
    """Choices behind the story slides: which group and neighborhood they follow and how many cells they show."""

    story_focus_group: str
    story_focus_min_opened: int
    story_growth_from: int
    story_spotlight: str
    story_spotlight_from: int
    story_spotlight_rings: int
    story_recent_years: int
    story_top_cells: int
    story_close_ratio: float
    story_next_years: int
    story_next_count: int
    story_space_min_gain: int
    story_covid_from: int
    story_covid_to: int


class RegionSettings(BaseSettings):
    region_sido_cd: str


settings = Settings()
