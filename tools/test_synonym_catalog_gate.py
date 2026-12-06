"""Тесты гейта SYNONYMS ↔ каталог инструментов (наряд #1297).

Правило, которое они держат: гейт пропускает чистое состояние и известную
базу, падает на любом НОВОМ расхождении и на искусственной инъекции, и в лог
не выпускает ни имён инструментов, ни слов словаря (репозиторий публичный).
"""
import json
import pathlib
import sys
import tempfile
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import synonym_catalog_gate as gate  # noqa: E402


def make_stub():
    """Поисковая семантика-заглушка: нормализация = нижний регистр."""
    mod = types.ModuleType("stub_search")

    def norm_token(word):
        return word.lower()

    class ToolSearch:
        def __init__(self, tools):
            self._df = {"name": {}, "category": {}, "desc": {}}
            self._fields = {}
            for tool in tools:
                fields = {}
                for field, text in (("name", tool.name.replace("_", " ")),
                                    ("category", tool.category or ""),
                                    ("desc", tool.description or "")):
                    terms = {}
                    for word in text.split():
                        terms[word.lower()] = terms.get(word.lower(), 0) + 1
                    fields[field] = terms
                    for term in terms:
                        self._df[field][term] = self._df[field].get(term, 0) + 1
                self._fields[tool.name] = fields

    mod.norm_token = norm_token
    mod.ToolSearch = ToolSearch
    mod.SYN_TABLE = {}
    mod.SYN_KEYS = []
    return mod


def clean_inputs():
    """Словарь и каталог, которые полностью согласованы: обе проверки зелёные."""
    synonyms = {"модул": ("module",), "форм": ("form",)}
    tools = [gate.Tool("get_module", "reads the module", "CODE"),
             gate.Tool("get_form", "reads the form", "FORMS")]
    return synonyms, tools


def baseline_for(dead=(), unc_name=(), unc_all=()):
    return {
        "schema": 1,
        "items": {
            "dead_value_tokens": [gate.sha256_of(x) for x in dead],
            "uncovered_tools_name_category": [gate.sha256_of(x) for x in unc_name],
            "uncovered_tools_all_fields": [gate.sha256_of(x) for x in unc_all],
        },
    }


class Основа(unittest.TestCase):
    def setUp(self):
        self.stub = make_stub()

    def run_gate(self, synonyms, tools, baseline, inject="none", sync=True):
        if sync:
            # согласованный индекс — как будто файл словаря и индекс собраны вместе
            self.stub.SYN_TABLE = dict(synonyms)
            self.stub.SYN_KEYS = sorted(synonyms)
        return gate.evaluate(self.stub, dict(synonyms), list(tools), baseline, inject)


class ЧистоеСостояние(Основа):
    def test_01_clean_passes(self):
        result = self.run_gate(*clean_inputs(), baseline_for())
        self.assertEqual(result["verdict"], "CONSISTENT")
        self.assertEqual(result["exit_code"], 0)

    def test_02_known_dead_passes(self):
        synonyms, tools = clean_inputs()
        synonyms["скорост"] = ("zz_dead_token",)
        result = self.run_gate(synonyms, tools, baseline_for(dead=["zz_dead_token"]))
        self.assertEqual(result["verdict"], "CONSISTENT")
        self.assertEqual(result["counts"]["dead_values"], 1)
        self.assertEqual(result["counts"]["dead_new"], 0)

    def test_03_resolved_dead_still_green(self):
        synonyms, tools = clean_inputs()
        result = self.run_gate(synonyms, tools,
                               baseline_for(dead=["zz_old_fixed_token"]))
        self.assertEqual(result["verdict"], "CONSISTENT")
        self.assertEqual(result["counts"]["dead_resolved"], 1)


class НовоеРасхождение(Основа):
    def test_01_new_dead_token_fails(self):
        synonyms, tools = clean_inputs()
        synonyms["типо"] = ("zz_typo_token",)
        result = self.run_gate(synonyms, tools, baseline_for())
        self.assertEqual(result["verdict"], "DRIFT")
        self.assertEqual(result["counts"]["dead_new"], 1)
        self.assertIn("zz_typo_token", result["details"]["new_dead_values"])

    def test_02_new_uncovered_tool_fails(self):
        synonyms, tools = clean_inputs()
        tools.append(gate.Tool("qqq_mystery", "", ""))
        result = self.run_gate(synonyms, tools, baseline_for())
        self.assertEqual(result["verdict"], "DRIFT")
        self.assertEqual(result["counts"]["uncovered_all_fields_new"], 1)
        self.assertEqual(result["counts"]["uncovered_name_category_new"], 1)

    def test_03_uncovered_only_by_desc_flags_name_coverage(self):
        synonyms, tools = clean_inputs()
        # слово формы живёт только в описании — имя и категория не покрыты
        tools.append(gate.Tool("qqq_mystery", "this reads the form", ""))
        result = self.run_gate(synonyms, tools, baseline_for())
        self.assertEqual(result["verdict"], "DRIFT")
        self.assertEqual(result["counts"]["uncovered_name_category"], 1)
        self.assertEqual(result["counts"]["uncovered_all_fields"], 0)

    def test_04_known_uncovered_tool_passes(self):
        synonyms, tools = clean_inputs()
        tools.append(gate.Tool("qqq_mystery", "", ""))
        result = self.run_gate(synonyms, tools,
                               baseline_for(unc_name=["qqq_mystery"],
                                            unc_all=["qqq_mystery"]))
        self.assertEqual(result["verdict"], "CONSISTENT")


class Структура(Основа):
    def test_01_empty_key_fails(self):
        synonyms, tools = clean_inputs()
        result = self.run_gate(synonyms, tools, baseline_for(), inject="corrupt")
        self.assertEqual(result["verdict"], "DRIFT")
        self.assertIn("key", result["structure"]["violations"])

    def test_02_uppercase_value_fails(self):
        synonyms, tools = clean_inputs()
        synonyms["модул"] = ("Module",)
        result = self.run_gate(synonyms, tools, baseline_for())
        self.assertIn("token", result["structure"]["violations"])
        self.assertEqual(result["exit_code"], 1)

    def test_03_index_mismatch_fails(self):
        synonyms, tools = clean_inputs()
        self.stub.SYN_TABLE = {"лишнее": ("x",)}
        self.stub.SYN_KEYS = sorted(synonyms)
        result = self.run_gate(synonyms, tools, baseline_for(), sync=False)
        self.assertIn("syn_table", result["structure"]["violations"])

    def test_04_empty_values_fail(self):
        synonyms, tools = clean_inputs()
        synonyms["форм"] = ()
        result = self.run_gate(synonyms, tools, baseline_for())
        self.assertIn("values", result["structure"]["violations"])


class Инъекции(Основа):
    def test_01_dangling_fails_only_consistency(self):
        synonyms, tools = clean_inputs()
        result = self.run_gate(synonyms, tools, baseline_for(), inject="dangling")
        self.assertEqual(result["verdict"], "DRIFT")
        self.assertEqual(result["counts"]["dead_new"], 1)
        self.assertTrue(result["structure"]["ok"])

    def test_02_uncovered_fails_coverage(self):
        synonyms, tools = clean_inputs()
        result = self.run_gate(synonyms, tools, baseline_for(), inject="uncovered")
        self.assertEqual(result["verdict"], "DRIFT")
        self.assertEqual(result["counts"]["uncovered_all_fields_new"], 1)

    def test_03_none_keeps_clean_green(self):
        synonyms, tools = clean_inputs()
        result = self.run_gate(synonyms, tools, baseline_for(), inject="none")
        self.assertEqual(result["verdict"], "CONSISTENT")


class БазаИЛог(Основа):
    def test_01_missing_baseline_fails_closed(self):
        synonyms, tools = clean_inputs()
        synonyms["скорост"] = ("zz_dead_token",)
        result = self.run_gate(synonyms, tools, None)
        self.assertEqual(result["baseline"], "absent")
        self.assertEqual(result["verdict"], "DRIFT")

    def test_02_bad_baseline_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "bad.json"
            path.write_text(json.dumps({
                "schema": 1,
                "items": {"dead_value_tokens": ["не-отпечаток"]},
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                gate.load_baseline(path)

    def test_03_log_has_no_product_strings(self):
        synonyms, tools = clean_inputs()
        synonyms["типо"] = ("zz_typo_token",)
        tools.append(gate.Tool("qqq_mystery", "reads the form", ""))
        result = self.run_gate(synonyms, tools, baseline_for())
        log = gate.render_log(result, source_sha="a" * 40)
        self.assertTrue(log.isascii(), "лог должен быть ASCII: публичный репозиторий")
        for secret in ("qqq_mystery", "zz_typo_token", "module", "form", "модул"):
            self.assertNotIn(secret, log)
        self.assertIn("VERDICT=DRIFT", log)
        self.assertIn("SYN_GATE_EXIT=1", log)

    def test_04_log_counters_match_state(self):
        synonyms, tools = clean_inputs()
        result = self.run_gate(synonyms, tools, baseline_for())
        log = gate.render_log(result)
        self.assertIn("CATALOG_TOOLS=2", log)
        self.assertIn("SYN_KEYS=2", log)
        self.assertIn("VERDICT=CONSISTENT", log)
        self.assertIn("SYN_GATE_EXIT=0", log)


if __name__ == "__main__":
    unittest.main()
