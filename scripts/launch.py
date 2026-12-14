"""Открытие браузера после готовности сервера."""

import threading
import time
import urllib.request
import webbrowser

import uvicorn


def open_page() -> None:
    """Дождаться успешного ответа."""
    for _ in range(60):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/", timeout=1):
                webbrowser.open("http://127.0.0.1:8000/")
                return
        except OSError:
            time.sleep(0.5)


if __name__ == "__main__":
    threading.Thread(target=open_page, daemon=True).start()
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
