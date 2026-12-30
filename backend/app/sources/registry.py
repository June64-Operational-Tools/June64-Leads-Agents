"""Lazy registry of lead sources, keyed by source name."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping

from app.sources.apify_maps import ApifyMapsSource
from app.sources.apollo import ApolloSource
from app.sources.base import Source
from app.sources.companies_house import CompaniesHouseSource
from app.sources.google_places import GooglePlacesSource
from app.sources.meta_ads import MetaAdsSource
from app.sources.overpass import OverpassSource
from app.sources.serper import SerperJobsSource, SerperPlacesSource

_FACTORIES: dict[str, Callable[[], Source]] = {
    GooglePlacesSource.name: GooglePlacesSource,
    SerperPlacesSource.name: SerperPlacesSource,
    SerperJobsSource.name: SerperJobsSource,
    OverpassSource.name: OverpassSource,
    ApifyMapsSource.name: ApifyMapsSource,
    ApolloSource.name: ApolloSource,
    CompaniesHouseSource.name: CompaniesHouseSource,
    MetaAdsSource.name: MetaAdsSource,
}


class _LazySources(Mapping[str, Source]):
    """Mapping that instantiates each source on first access so importing the registry stays side-effect free."""

    def __init__(self, factories: Mapping[str, Callable[[], Source]]) -> None:
        self._factories = factories
        self._instances: dict[str, Source] = {}

    def __getitem__(self, name: str) -> Source:
        if name not in self._instances:
            self._instances[name] = self._factories[name]()
        return self._instances[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._factories)

    def __len__(self) -> int:
        return len(self._factories)


SOURCES: Mapping[str, Source] = _LazySources(_FACTORIES)


def get_source(name: str) -> Source:
    """Return the singleton source instance for ``name``; raises KeyError for unknown names."""
    return SOURCES[name]


def available_sources() -> list[str]:
    """Names of sources whose credentials are configured (or that need none), in registry order."""
    return [name for name in SOURCES if SOURCES[name].available()]
