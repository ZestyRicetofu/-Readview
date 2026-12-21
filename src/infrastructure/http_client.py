"""`HttpClient` port implementation backed by `requests`."""

from __future__ import annotations

import requests

from application.ports import HttpConnectionError, HttpError


class RequestsHttpClient:
    def get(self, url, *, headers=None, timeout=15, allow_redirects=False):
        try:
            return requests.get(url, headers=headers, timeout=timeout, allow_redirects=allow_redirects)
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise HttpConnectionError(str(exc)) from exc
        except requests.RequestException as exc:
            raise HttpError(str(exc)) from exc

    def post_json(self, url, *, json, headers=None, timeout=90):
        try:
            return requests.post(url, json=json, headers=headers, timeout=timeout)
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise HttpConnectionError(str(exc)) from exc
        except requests.RequestException as exc:
            raise HttpError(str(exc)) from exc
