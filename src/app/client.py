"""Контракт клиента SampleAPIs Coffee.

Коллекция: GET/POST https://api.sampleapis.com/coffee/hot.
Ресурс: GET/PUT/PATCH/DELETE /coffee/hot/{id}.
Accept: application/json; для POST/PUT/PATCH requests также устанавливает
Content-Type: application/json через json=payload.

POST: JSON-объект с четырьмя обязательными полями:
* title — string, в клиенте непустая строка;
* description — string (может быть пустой);
* ingredients — array of string (может быть пустым);
* image — string (URL изображения или пустая строка).

Сервер назначает id (integer для автоматически созданной записи). Клиент
не передаёт id в POST, чтобы не рисковать чужими записями. PUT требует все
четыре поля, необязательный id должен совпадать с URI. PATCH требует непустой
набор известных изменяемых полей, без id.

Ответы: GET collection — 200, массив JSON-объектов; GET item, PUT, PATCH —
200, JSON-объект; POST — 201, объект с id и полями напитка, Location;
для совместимости POST также принимает 200. DELETE — 200 с {} либо 204;
JSON на успешном DELETE не разбирается.

400 — некорректное тело или параметры, 404 — отсутствующий ресурс;
остальные неуспешные статусы — CoffeeApiError. Ошибки сети, таймаута,
формата ответа и локальной валидации классифицируются отдельно. Retry
не используется, поскольку POST после таймаута мог фактически выполниться.

Наблюдения из задания (mock_server/README.md) и локального мока:
сервер проверяет наличие обязательных полей, но не их типы и значения;
лишние поля POST/PUT сохраняются, отсутствующий id даёт 404 и {}, удаление
возвращает 200 и {}. Локальная валидация исходящих данных намеренно строже.
В публичном каталоге есть старые некорректные записи: список проверяется
как массив объектов, а чтение отдельной записи — как объект с нужным id,
без отклонения всего каталога из-за типов существующих полей.

Фильтрация: title (точное совпадение), q (поиск по тексту).
Сортировка: _sort=id|title|description|image и _order=asc|desc.
Пагинация: _page и _limit, X-Total-Count и Link в ответе.
list_drinks() сохраняет исходный интерфейс, list_page() также возвращает
доступные метаданные пагинации. Примеры — в README и новых тестах.
"""

from dataclasses import dataclass
from math import isfinite
from typing import Literal

import requests

from app.exceptions import CoffeeApiError, CoffeeNotFoundError

JsonObject = dict[str, object]
QueryParams = dict[str, str | int]
SortField = Literal["id", "title", "description", "image"]
SortOrder = Literal["asc", "desc"]

FIELDS = {"title", "description", "ingredients", "image"}
EXPECTED_STATUSES = {
    "GET": {200},
    "POST": {200, 201},
    "PUT": {200},
    "PATCH": {200},
    "DELETE": {200, 204},
}


@dataclass(frozen=True)
class DrinkPage:
    items: list[JsonObject]
    page: int
    limit: int
    total: int | None
    link: str | None

    @property
    def has_more(self) -> bool | None:
        if self.total is None:
            return None
        return self.page * self.limit < self.total


class SampleApisCoffeeClient:
    def __init__(
        self,
        base_url: str = "https://api.sampleapis.com/coffee/hot",
        timeout: float = 10.0,
    ) -> None:
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not isfinite(timeout)
            or timeout <= 0
        ):
            raise CoffeeApiError(
                "Таймаут должен быть положительным конечным числом", kind="validation"
            )
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    def list_drinks(
        self,
        *,
        title: str | None = None,
        search: str | None = None,
        sort_by: SortField | None = None,
        order: SortOrder = "asc",
        page: int | None = None,
        limit: int | None = None,
    ) -> list[JsonObject]:
        params = self._list_params(title, search, sort_by, order, page, limit)
        items, _ = self._list_response(params)
        return items

    def list_page(
        self,
        *,
        page: int = 1,
        limit: int = 10,
        title: str | None = None,
        search: str | None = None,
        sort_by: SortField = "id",
        order: SortOrder = "asc",
    ) -> DrinkPage:
        if page is None or limit is None:
            raise CoffeeApiError(
                "Номер страницы и размер обязательны", kind="validation"
            )
        params = self._list_params(title, search, sort_by, order, page, limit)
        items, response = self._list_response(params)
        count = response.headers.get("X-Total-Count")
        try:
            total = int(count) if count is not None else None
            if total is not None and total < len(items):
                raise ValueError("invalid total")
        except ValueError as error:
            raise CoffeeApiError(
                "Некорректный X-Total-Count",
                kind="response",
                status_code=response.status_code,
            ) from error
        return DrinkPage(items, page, limit, total, response.headers.get("Link"))

    @staticmethod
    def _list_params(
        title: str | None,
        search: str | None,
        sort_by: SortField | None,
        order: SortOrder,
        page: int | None,
        limit: int | None,
    ) -> QueryParams:
        params: QueryParams = {}
        for key, value in (("title", title), ("q", search)):
            if value is not None:
                if not isinstance(value, str):
                    raise CoffeeApiError(f"{key}: ожидается строка", kind="validation")
                params[key] = value
        if sort_by is not None and sort_by not in (
            "id",
            "title",
            "description",
            "image",
        ):
            raise CoffeeApiError("Неизвестное поле сортировки", kind="validation")
        if order not in ("asc", "desc") or (sort_by is None and order != "asc"):
            raise CoffeeApiError("Некорректный порядок сортировки", kind="validation")
        if sort_by is not None:
            params.update({"_sort": sort_by, "_order": order})
        for key, value in (("_page", page), ("_limit", limit)):
            if value is not None:
                if type(value) is not int or value < 1:
                    raise CoffeeApiError(
                        f"{key}: ожидается целое число >= 1", kind="validation"
                    )
                params[key] = value
        return params

    def _list_response(
        self, params: QueryParams
    ) -> tuple[list[JsonObject], requests.Response]:
        response = self._request("GET", params=params)
        data = self._decode_json(response)
        if not isinstance(data, list) or not all(
            isinstance(item, dict) for item in data
        ):
            raise CoffeeApiError(
                "Ожидался массив объектов напитков",
                kind="response",
                status_code=response.status_code,
            )
        return data, response

    @staticmethod
    def _path(drink_id: int) -> str:
        if type(drink_id) is not int or drink_id < 0:
            raise CoffeeApiError(
                "id должен быть неотрицательным целым числом", kind="validation"
            )
        return f"/{drink_id}"

    @staticmethod
    def _validate_payload(
        method: str, payload: JsonObject, drink_id: int | None = None
    ) -> None:
        if not isinstance(payload, dict) or not payload:
            raise CoffeeApiError("Ожидался непустой JSON-объект", kind="validation")
        allowed = FIELDS | ({"id"} if method == "PUT" else set())
        if set(payload) - allowed:
            raise CoffeeApiError("Тело содержит недопустимые поля", kind="validation")
        if method in ("POST", "PUT") and not FIELDS <= payload.keys():
            raise CoffeeApiError(
                "Не заполнены все обязательные поля", kind="validation"
            )
        if "id" in payload and (
            type(payload["id"]) is not int or payload["id"] != drink_id
        ):
            raise CoffeeApiError("id в теле PUT не совпадает с URI", kind="validation")
        for key in FIELDS & payload.keys():
            value = payload[key]
            if key == "ingredients":
                valid = isinstance(value, list) and all(
                    isinstance(item, str) for item in value
                )
            else:
                valid = isinstance(value, str) and (
                    key != "title" or bool(value.strip())
                )
            if not valid:
                raise CoffeeApiError(f"Некорректное поле {key}", kind="validation")

    def get_drink(self, drink_id: int) -> JsonObject:
        return self._request_object("GET", self._path(drink_id), drink_id=drink_id)

    def create_drink(self, payload: JsonObject) -> JsonObject:
        self._validate_payload("POST", payload)
        return self._request_object("POST", payload=payload)

    def replace_drink(self, drink_id: int, payload: JsonObject) -> JsonObject:
        path = self._path(drink_id)
        self._validate_payload("PUT", payload, drink_id)
        return self._request_object("PUT", path, payload, drink_id=drink_id)

    def update_drink(self, drink_id: int, changes: JsonObject) -> JsonObject:
        path = self._path(drink_id)
        self._validate_payload("PATCH", changes)
        return self._request_object("PATCH", path, changes, drink_id=drink_id)

    def delete_drink(self, drink_id: int) -> None:
        self._request("DELETE", self._path(drink_id))

    def _request_object(
        self,
        method: str,
        path: str = "",
        payload: JsonObject | None = None,
        *,
        drink_id: int | None = None,
    ) -> JsonObject:
        response = self._request(method, path, payload)
        data = self._decode_json(response)
        if (
            not isinstance(data, dict)
            or type(data.get("id")) is not int
            or data["id"] < 0
        ):
            raise CoffeeApiError(
                "Ожидался объект напитка с целочисленным id",
                kind="response",
                status_code=response.status_code,
            )
        if drink_id is not None and data["id"] != drink_id:
            raise CoffeeApiError(
                "id в ответе не совпадает с URI",
                kind="response",
                status_code=response.status_code,
            )
        return data

    @staticmethod
    def _decode_json(response: requests.Response) -> object:
        media_type = (
            response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        )
        if media_type != "application/json" and not (
            media_type.startswith("application/") and media_type.endswith("+json")
        ):
            raise CoffeeApiError(
                "Ответ не JSON",
                kind="response",
                status_code=response.status_code,
            )
        if not response.content:
            raise CoffeeApiError(
                "Ответ не содержит JSON-тела",
                kind="response",
                status_code=response.status_code,
            )
        try:
            return response.json()
        except ValueError as error:
            raise CoffeeApiError(
                "Некорректный JSON",
                kind="response",
                status_code=response.status_code,
            ) from error

    def _request(
        self,
        method: str,
        path: str = "",
        payload: JsonObject | None = None,
        *,
        params: QueryParams | None = None,
    ) -> requests.Response:
        url = f"{self._base_url}{path}"
        try:
            response = requests.request(
                method,
                url,
                json=payload,
                params=params,
                timeout=self._timeout,
                headers={"Accept": "application/json"},
                allow_redirects=False,
            )
        except requests.Timeout as error:
            raise CoffeeApiError(f"{method}: истёк таймаут", kind="timeout") from error
        except requests.RequestException as error:
            raise CoffeeApiError(f"{method}: сетевая ошибка", kind="network") from error
        if response.status_code == 404:
            raise CoffeeNotFoundError(
                f"Не найдено: {method} {url}",
                kind="not_found",
                status_code=404,
            )
        if response.status_code not in EXPECTED_STATUSES[method]:
            raise CoffeeApiError(
                f"{method} {url}: неожиданный HTTP {response.status_code}",
                kind="http",
                status_code=response.status_code,
            )
        return response
