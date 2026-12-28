"""`WeReadGateway` port implementation delegating to `infrastructure.weread.client`."""

from __future__ import annotations

from typing import Any

from infrastructure.weread import client as weread_client


class WeReadHttpGateway:
    @property
    def sync_overview_workers(self) -> int:
        return weread_client.SYNC_OVERVIEW_WORKERS

    @property
    def sync_book_notes_workers(self) -> int:
        return weread_client.SYNC_BOOK_NOTES_WORKERS

    @property
    def sync_readtime_workers(self) -> int:
        return weread_client.SYNC_READTIME_WORKERS

    def call_gateway(self, api_key: str, path: str, *args: Any, **kwargs: Any):
        return weread_client.call_gateway(api_key, path, *args, **kwargs)

    def fetch_notebooks(self, api_key: str, *args: Any, **kwargs: Any):
        return weread_client.fetch_notebooks(api_key, *args, **kwargs)

    def fetch_book_notes(self, api_key: str, book_id: str, *args: Any, **kwargs: Any):
        return weread_client.fetch_book_notes(api_key, book_id, *args, **kwargs)

    def fetch_reading_calendar(self, api_key: str, year: int, month: int, *args: Any, **kwargs: Any):
        return weread_client.fetch_reading_calendar(api_key, year, month, *args, **kwargs)

    def fetch_reading_stats_overview(self, api_key: str, **kwargs: Any):
        return weread_client.fetch_reading_stats_overview(api_key, **kwargs)

    def parse_reading_calendar_data(self, data: dict[str, Any], year: int, month: int):
        return weread_client._parse_reading_calendar_data(data, year, month)

    def fetch_book_recommendations(self, api_key: str, **kwargs: Any):
        return weread_client.fetch_book_recommendations(api_key, **kwargs)

    def fetch_similar_books(self, api_key: str, book_id: str, **kwargs: Any):
        return weread_client.fetch_similar_books(api_key, book_id, **kwargs)

    def search_store(self, api_key: str, keyword: str, **kwargs: Any):
        return weread_client.search_store(api_key, keyword, **kwargs)

    def fetch_book_info(self, api_key: str, book_id: str):
        return weread_client.fetch_book_info(api_key, book_id)

    def test_connection(self, api_key: str):
        return weread_client.test_connection(api_key)

    def get_skill_version(self) -> str:
        return weread_client.get_skill_version()

    def set_skill_version(self, version: str) -> str:
        return weread_client.set_skill_version(version)
