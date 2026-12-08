"""Общие опции и фикстуры прогона тестов формы v8.

    pytest tests_form_v8.py -v --base-url=http://127.0.0.1:8931
    pytest tests_form_v8.py -v --file /path/to/form.html
"""
import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "known_defect: подтверждённый дефект (канона или seed переноса); "
        "в CI обязан оставаться красным — если стал зелёным, маркер нужно снять")


def pytest_addoption(parser):
    parser.addoption("--base-url", action="store", default=None,
                     help="адрес стенда формы (http://127.0.0.1:PORT/)")
    parser.addoption("--file", action="store", default=None,
                     help="путь к файлу формы для прогона через file://")
    parser.addoption("--model-json", action="store", default=None,
                     help="JSON с числами продуктовой модели (counters, served)")
    parser.addoption("--rendered", action="store", default=None,
                     help="отрендеренная живая страница формы")
    parser.addoption("--banned-model-json", action="store", default=None,
                     help="JSON модели с запретом (до/после)")
    parser.addoption("--banned-rendered", action="store", default=None,
                     help="живая страница с запретом")
    parser.addoption("--mcp-names", action="store", default=None,
                     help="JSON с именами, которые отдаёт стенд tools/list")
    parser.addoption("--work-dir", action="store", default=None,
                     help="каталог прогона (рендеры и модели)")


@pytest.fixture(scope="session")
def browser():
    """Один браузер на прогон.

    Фикстура общая для всех файлов: если у каждого модуля будет свой `browser`,
    Playwright Sync API поднимет два sync_playwright одновременно и упадёт
    («You're using Playwright Sync API inside the asyncio loop»).
    """
    playwright_api = pytest.importorskip("playwright.sync_api")
    with playwright_api.sync_playwright() as pw:
        instance = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        yield instance
        instance.close()
