"""
Описание запроса создания горячего кофе
---------------------------------------

Метод и URL
    POST https://api.sampleapis.com/coffee/hot

Заголовки
    Content-Type: application/json. Обязателен: без него сервер не понимает, что
    тело это JSON, и отвечает 400. Библиотека requests ставит заголовок сама,
    если передать тело через json=payload.

Тело запроса (JSON-объект)
    | поле        | тип              | обязательное | ограничения                 |
    |-------------|------------------|--------------|-----------------------------|
    | title       | string           | да           | название напитка            |
    | description | string           | да           | описание                    |
    | ingredients | array of string  | да           | список ингредиентов         |
    | image       | string           | да           | ссылка на картинку, "" можно |

    Лишние поля сервер не отклоняет, а сохраняет вместе с записью.

Кто что задаёт
    Клиент: title, description, ingredients, image (в title добавляем метку
    запуска, чтобы найти свою запись).
    Сервер: id. Клиент его не передаёт, id приходит в ответе на POST.

Успешный ответ
    201 Created, заголовок Location: /coffee/hot/{id}, тело: JSON-объект с
    отправленными полями и назначенным id. Статус и заголовок наблюдались на
    локальном моке; на настоящем API сценарий получал успешный ответ с id.
    Клиент принимает любой статус 2xx.

Ошибка
    400 Bad Request, если нет одного из обязательных полей или тело не разобрано
    как JSON. В теле: error, message, expected (ожидаемая форма) и received
    (что получил сервер).

Подтверждено запросами
    На настоящем API (запуск сценария): POST с четырьмя полями создаёт запись,
    сервер назначает id и возвращает его в ответе; запись затем читается,
    заменяется, изменяется и удаляется.
    На локальном моке, повторяющем поведение API (curl и лог мока):
    - успешный POST возвращает 201;
    - четыре поля обязательны (POST без image даёт 400);
    - без заголовка Content-Type: application/json тело не разбирается (400);
    - сервер не проверяет типы значений: title: 5 и ingredients: "E" проходят,
      запись создаётся (201).

Проверяется только в клиенте
    Ограничения на значения (непустой title, ingredients как список строк)
    договорённость клиента. Сервер их не проверяет, и дополнительной локальной
    валидации в клиенте нет. Клиент проверяет статус ответа, заголовок
    Content-Type и то, что тело ответа это JSON-объект.
"""

import requests  
  
from app.exceptions import CoffeeApiError, CoffeeNotFoundError  
  
JsonObject = dict[str, object]  
  
  
class SampleApisCoffeeClient:  
    def __init__(  
        self,  
        base_url: str = "https://api.sampleapis.com/coffee/hot",  
        timeout: float = 10.0,  
    ) -> None:  
        self._base_url = base_url.rstrip("/")  
        self._timeout = timeout  
  
    def list_drinks(self) -> list[JsonObject]:  
        return self._request_json("GET")  
  
    def get_drink(self, drink_id: int) -> JsonObject:  
        return self._request_json("GET", f"/{drink_id}")  
  
    def create_drink(self, payload: JsonObject) -> JsonObject:  
        return self._request_json("POST", "", payload)  
  
    def replace_drink(self, drink_id: int, payload: JsonObject) -> JsonObject:  
        return self._request_json("PUT", f"/{drink_id}", payload)  
  
    def update_drink(self, drink_id: int, changes: JsonObject) -> JsonObject:  
        return self._request_json("PATCH", f"/{drink_id}", changes)  
  
    def delete_drink(self, drink_id: int) -> None:  
        # Тело ответа на DELETE не разбираем: достаточно проверить статус.  
        self._request("DELETE", f"/{drink_id}")  
  
    def _request_json(self, method, path="", payload=None):  
        response = self._request(method, path, payload)  
        if "application/json" not in response.headers.get("Content-Type", ""):  
            raise CoffeeApiError("Ответ не JSON")  
        try:  
            return response.json()  
        except ValueError as error:  
            raise CoffeeApiError(f"Некорректный JSON: {error}") from error  
  
    def _request(  
        self,  
        method: str,  
        path: str = "",  
        payload: JsonObject | None = None,  
    ) -> requests.Response:  
        url = f"{self._base_url}{path}"  
        try:  
            response = requests.request(  
                method, url, json=payload, timeout=self._timeout  
            )  
        except requests.RequestException as error:  
            raise CoffeeApiError(f"Ошибка запроса {method} {url}: {error}") from error  
        if response.status_code == 404:  
            raise CoffeeNotFoundError(f"Не найдено: {method} {url}")  
        if not 200 <= response.status_code < 300:  
            raise CoffeeApiError(f"{method} {url} вернул {response.status_code}")  
        return response  