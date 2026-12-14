"""Точка входа сервера и локальные ресурсы интерфейса."""

import logging
from pathlib import Path

import plotly
from cryptography.fernet import InvalidToken
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from swagger_ui_bundle import swagger_ui_path

from app.api.routes import accounts, inventory, scenarios

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Стоимость хранения", version="1.0", docs_url=None, redoc_url=None)
for router in (accounts.router, scenarios.router, inventory.router):
    app.include_router(router)
app.mount("/static", StaticFiles(directory="app/static"))
app.mount("/swagger", StaticFiles(directory=swagger_ui_path))


@app.get("/docs", include_in_schema=False)
async def docs() -> HTMLResponse:
    """Локальный Swagger UI."""
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title="TCO API",
        swagger_js_url="/swagger/swagger-ui-bundle.js",
        swagger_css_url="/swagger/swagger-ui.css",
        swagger_favicon_url="/static/logo.svg",
    )


@app.get("/plotly.js", include_in_schema=False)
async def plots() -> FileResponse:
    """Интерактивные графики без CDN."""
    return FileResponse(
        Path(plotly.__file__).parent / "package_data" / "plotly.min.js",
        media_type="text/javascript",
    )


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    """Открыть пользовательский интерфейс."""
    return FileResponse("app/templates/index.html")


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
    """Не возвращать исходное содержимое формы с паролем."""
    item = error.errors()[0]
    names = {
        "username": "«Логин» (3–100 букв, цифр, точка, дефис или подчёркивание)",
        "password": "«Пароль» (8–128 символов)",
        "name": "«Название» (1–200 символов)",
        "growth_rate": "«Рост» (0–100 %)",
        "data_volume_gb": "«Объём» (до 9 знаков после запятой)",
        "storage_period_months": "«Срок» (от 1 до 600 месяцев)",
    }
    field = str(item["loc"][-1])
    msg = (
        item["msg"].removeprefix("Value error, ")
        if item["type"] == "value_error"
        else "Проверьте значение и допустимый диапазон поля " + names.get(field, field)
    )
    return JSONResponse({"detail": msg}, 422)


@app.exception_handler(IntegrityError)
async def conflict(request: Request, error: IntegrityError) -> JSONResponse:
    """Объяснить конфликт уникальности."""
    return JSONResponse(
        {"detail": "Запись уже существует. Проверьте логин или тип варианта."}, 409
    )


@app.exception_handler(InvalidToken)
async def damaged(request: Request, error: InvalidToken) -> JSONResponse:
    """Остановить чтение повреждённой копии."""
    return JSONResponse(
        {"detail": "Ошибка целостности данных. Проверьте копию и ключ."}, 409
    )


@app.exception_handler(Exception)
async def unexpected(request: Request, error: Exception) -> JSONResponse:
    """Зафиксировать сбой без вывода секретов пользователю."""
    logging.error("Сбой %s на %s", type(error).__name__, request.url.path)
    return JSONResponse(
        {"detail": "Операция отменена. Проверьте доступ к базе и каталогу данных."}, 500
    )
