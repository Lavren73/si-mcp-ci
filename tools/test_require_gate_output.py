#!/usr/bin/env python3
"""Тесты сторожа require_gate_output: зелёный вход зелёный, нулевой вход красный.

Кто:    участник №16 (агент si-mcp-agent).
Когда:  05.12.2026.
Что:    Юнит-тесты fail-closed сторожа из наряда SI-MCP #1294.
Почему: Сторож — единственная линия обороны между «гейт проверил» и «гейт
        ничего не проверил». Если сторож сам станет ложно-зелёным, класс К-05
        вернётся в CI незаметно.
Основание: наряд #1294; образец оформления — tools/test_watchdog_verdict.py.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from require_gate_output import main, посчитать_файлы, проверить_лог  # noqa: E402


class ПроверкаЛога(unittest.TestCase):
    """Разбор лога гейта: доказательство есть или его нет."""

    def test_текстовый_гейт_с_файлами_засчитан(self):
        ok, счётчик, _ = проверить_лог("проверено файлов: 349\nИТОГ: чисто", "text")
        self.assertTrue(ok)
        self.assertEqual(счётчик, 349)

    def test_текстовый_гейт_на_пустом_дереве_не_засчитан(self):
        # Точный вывод ложно-зелёного прогона на exact final@85b6db4c.
        ok, счётчик, _ = проверить_лог("проверено файлов: 0\nИТОГ: чисто", "text")
        self.assertFalse(ok)
        self.assertEqual(счётчик, 0)

    def test_пустой_лог_не_засчитан(self):
        for вид in ("text", "passed", "docs-ok"):
            ok, _, _ = проверить_лог("", вид)
            self.assertFalse(ok, вид)

    def test_гейт_с_нулем_проверок_не_засчитан(self):
        # tests/test_form_roundtrip.py с пустым списком тестов печатает ровно это.
        ok, счётчик, _ = проверить_лог("Запуск 0 тестов\nРезультат: 0 passed, 0 failed",
                                        "passed")
        self.assertFalse(ok)
        self.assertEqual(счётчик, 0)

    def test_гейт_с_проверками_засчитан(self):
        ok, счётчик, _ = проверить_лог("Результат: 15 passed, 0 failed", "passed")
        self.assertTrue(ok)
        self.assertEqual(счётчик, 15)

    def test_берётся_максимум_из_нескольких_строк(self):
        ok, счётчик, _ = проверить_лог("Результат: 0 passed, 0 failed\n"
                                       "Результат: 20 passed, 0 failed", "passed")
        self.assertTrue(ok)
        self.assertEqual(счётчик, 20)

    def test_docs_ok_засчитан_и_при_красном_вердикте(self):
        ok, _, _ = проверить_лог("Н-01: OK — все имена ≤80, пути ≤255", "docs-ok")
        self.assertTrue(ok)
        ok, _, _ = проверить_лог("Н-01: найдены длинные имена", "docs-ok")
        self.assertTrue(ok)

    def test_неизвестный_вид_гейта_ошибка(self):
        with self.assertRaises(ValueError):
            проверить_лог("что угодно", "несуществующий")


class ПодсчётФайлов(unittest.TestCase):
    """Каталог-вход: пустой каталог обязан красеть."""

    def test_пустой_каталог_даёт_ноль(self):
        with tempfile.TemporaryDirectory() as каталог:
            self.assertEqual(посчитать_файлы(каталог), 0)

    def test_несуществующий_каталог_даёт_ноль(self):
        self.assertEqual(посчитать_файлы("/нет/такого/каталога"), 0)

    def test_каталог_с_файлами_считается(self):
        with tempfile.TemporaryDirectory() as каталог:
            with open(os.path.join(каталог, "a.md"), "w", encoding="utf-8") as поток:
                поток.write("текст\n")
            os.mkdir(os.path.join(каталог, "вложенный"))
            with open(os.path.join(каталог, "вложенный", "b.md"), "w",
                      encoding="utf-8") as поток:
                поток.write("текст\n")
            self.assertEqual(посчитать_файлы(каталог), 2)


class КодыВозврата(unittest.TestCase):
    """CLI: код 2 на нулевом входе, код 0 на нормальном."""

    def _лог(self, содержимое):
        поток = tempfile.NamedTemporaryFile("w", suffix=".log", delete=False,
                                           encoding="utf-8")
        поток.write(содержимое)
        поток.close()
        self.addCleanup(os.unlink, поток.name)
        return поток.name

    def test_нормальный_вход_даёт_ноль(self):
        лог = self._лог("проверено файлов: 349\nИТОГ: чисто\n")
        self.assertEqual(main(["--log", лог, "--kind", "text"]), 0)

    def test_нулевой_вход_даёт_два(self):
        лог = self._лог("проверено файлов: 0\nИТОГ: чисто\n")
        self.assertEqual(main(["--log", лог, "--kind", "text"]), 2)

    def test_пустой_каталог_даёт_два(self):
        лог = self._лог("Н-01: OK — все имена ≤80, пути ≤255\n")
        with tempfile.TemporaryDirectory() as каталог:
            self.assertEqual(main(["--log", лог, "--kind", "docs-ok",
                                   "--files-in", каталог]), 2)

    def test_нет_файла_лога_даёт_ошибку_вызова(self):
        self.assertEqual(main(["--log", "/нет/такого/лога.log", "--kind", "text"]), 1)


if __name__ == "__main__":
    unittest.main()
