import argparse
from math import isfinite
from uuid import uuid4

from app.client import JsonObject, SampleApisCoffeeClient
from app.exceptions import CoffeeApiError, CoffeeNotFoundError

DEFAULT_BASE_URL = "https://api.sampleapis.com/coffee/hot"


def check_fields(actual: JsonObject, expected: JsonObject, stage: str) -> None:
    for key, value in expected.items():
        if actual.get(key) != value:
            raise ValueError(f"{stage}: поле {key!r} не совпадает с ожидаемым")


def cleanup(client: SampleApisCoffeeClient, drink_id: int, marker: str) -> None:
    """Не удалять чужую запись, если сервер повторно выдал тот же id."""
    try:
        record = client.get_drink(drink_id)
        title = record.get("title")
        if not isinstance(title, str) or marker not in title:
            print(f"id={drink_id}: метка не совпадает; запись не удалена.")
            return
        client.delete_drink(drink_id)
        print(f"Очистка: удалён id={drink_id}")
    except CoffeeNotFoundError:
        pass
    except CoffeeApiError as error:
        print(f"Не удалось безопасно очистить id={drink_id}: {error}. Метка: {marker}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Сценарий для SampleAPIs Coffee")
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="адрес коллекции (по умолчанию публичный API)",
    )
    parser.add_argument(
        "--timeout", type=float, default=10.0, help="таймаут в секундах"
    )
    args = parser.parse_args(argv)
    if not isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout должен быть больше нуля")

    client = SampleApisCoffeeClient(base_url=args.base_url, timeout=args.timeout)
    marker = uuid4().hex
    created_id: int | None = None
    try:
        print("1. GET список напитков")
        drinks = client.list_drinks()
        print(f"   получено напитков: {len(drinks)}")
        page = client.list_page(search="coffee", sort_by="title", order="asc", limit=5)
        print(f"   поиск coffee, сортировка title, первая страница: {len(page.items)}")
        print(
            f"   всего после фильтрации: {page.total if page.total is not None else 'не сообщено'}"
        )
        print(f"   есть следующая страница: {page.has_more}")

        print("2. POST создаём напиток")
        payload = {
            "title": f"Group coffee {marker}",
            "description": "Hot drink",
            "ingredients": ["Water", "Coffee"],
            "image": "https://example.com/coffee.jpg",
        }

        try:
            created = client.create_drink(payload)
        except CoffeeApiError as error:
            print(f"POST не подтверждён: {error}")
            if error.kind == "validation" or error.status_code == 400:
                print("Создание отклонено; исправьте данные запроса.")
            else:
                print(
                    f"Результат создания неизвестен. Проверьте вручную по метке: {marker}"
                )
            # POST не повторяем автоматически при любом исходе.
            return 1
        raw_id = created.get("id")
        if type(raw_id) is not int:
            raise ValueError(f"POST вернул некорректный id: {raw_id!r}")
        created_id = raw_id  # Сохраняем id до дальнейшей проверки полей.
        check_fields(created, payload, "POST")
        print(f"   создан id={created_id}")

        print("3. GET по id и сравнение полей")
        got = client.get_drink(created_id)
        check_fields(got, payload, "GET после POST")
        print("   поля совпадают")

        print("4. PUT полная замена")
        replaced = {
            "title": f"Replaced coffee {marker}",
            "description": "Replaced description",
            "ingredients": ["Espresso"],
            "image": "https://example.com/replaced.jpg",
        }
        check_fields(client.replace_drink(created_id, replaced), replaced, "PUT")
        check_fields(client.get_drink(created_id), replaced, "GET после PUT")
        print("   все поля заменены")

        print("5. PATCH частичное изменение")
        changes = {"description": "Patched description"}
        expected = {**replaced, **changes}
        check_fields(client.update_drink(created_id, changes), expected, "PATCH")
        check_fields(client.get_drink(created_id), expected, "GET после PATCH")
        print("   description изменено, остальные поля сохранились")

        print("6. DELETE и проверка 404")
        client.delete_drink(created_id)
        try:
            client.get_drink(created_id)
        except CoffeeNotFoundError:
            print("   получен ожидаемый 404, запись удалена")
            created_id = None
        else:
            raise ValueError("После DELETE запись всё ещё доступна")
    except (CoffeeApiError, ValueError) as error:
        print(f"Ошибка: {error}. Метка группы: {marker}")
        return 1
    finally:
        if created_id is not None:
            cleanup(client, created_id, marker)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
