"""
PUBLIC API of stage 01, locator discovery: crawl the application under test and return its pages, UI states, elements
and validated locators (schema 1.2 page documents). Built by a teammate (discovery-engine/; the only changes are listed in discovery-engine/CHANGES-FROM-TEAMMATE.md); this package is
the thin adapter the rest of the backend uses. Stage 01 imports nothing from other stages.

Integration contract (as reserved in the TypeScript version):
    discover(project_dir, start_url=..., username=..., password=..., max_pages=...) -> DiscoveryResult(pages={url: doc})
Stage 02 turns each page document into a screen of the locator file (crawl_import.merge_crawl).
Runtime agent: the Locator agent, when a pipeline run is started with locatorSource 'discovery'.
"""
from .service import DiscoveryError, DiscoveryResult, discover, read_pages, work_dir  # noqa: F401

LOCATOR_DISCOVERY_AVAILABLE = True
