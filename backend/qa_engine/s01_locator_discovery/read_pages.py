"""
Reads page documents (schema 1.2) out of a discovery database through the engine's PUBLIC API
(discovery_engine.list_extracted_urls / get_page_data), never through SQL or the pages/*.json exports.
Runs as its own process:  python read_pages.py <engine_dir> <database_path> <base_url> [url ...]
Prints {"urls": [...], "pages": {url: document}} as JSON on stdout.
"""
import json
import sys
from pathlib import Path


def main() -> None:
    engine_dir, db_path, base_url, *wanted = sys.argv[1:]
    sys.path.insert(0, engine_dir)
    if not Path(db_path).exists():  # get_page_data would create an empty database (D6)
        print(json.dumps({"urls": [], "pages": {}}))
        return
    from discovery_engine import get_page_data, list_extracted_urls

    urls = list_extracted_urls(base_url, db_path)
    targets = wanted or urls
    pages = {}
    for url in targets:
        doc = get_page_data(url, db_path)
        if doc is not None:
            pages[url] = doc
    print(json.dumps({"urls": urls, "pages": pages}, ensure_ascii=False))


if __name__ == "__main__":
    main()
