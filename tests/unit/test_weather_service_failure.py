"""The key of the weather service stays on the server, also when the service fails."""

from pathlib import Path
from typing import Any

import aiohttp
import pytest
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL

from adk_stream_protocol.ags import tools


class WeatherServiceWithAnHtmlPage:
    """Answers with status 200 and a page that is not JSON, as a proxy in between does."""

    status = 200

    async def __aenter__(self) -> WeatherServiceWithAnHtmlPage:
        return self

    async def __aexit__(self, *_: object) -> None:
        pass

    def get(self, url: str, params: dict[str, str]) -> WeatherServiceWithAnHtmlPage:
        self._url = URL(url).with_query(params)
        return self

    async def json(self) -> Any:
        headers = CIMultiDictProxy(CIMultiDict[str]())
        request = aiohttp.RequestInfo(self._url, "GET", headers, self._url)
        raise aiohttp.ContentTypeError(request, (), message="unexpected mimetype: text/html")


async def test_failure_of_the_weather_service_does_not_tell_the_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # given
    monkeypatch.setenv("OPENWEATHERMAP_API_KEY", "secret-key")
    monkeypatch.setattr(tools, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(tools.aiohttp, "ClientSession", WeatherServiceWithAnHtmlPage)

    # when
    answer = await tools.get_weather("Tokyo")

    # then
    assert answer == {
        "error": "ContentTypeError",
        "location": "Tokyo",
        "note": "Exception occurred while fetching weather data",
    }
