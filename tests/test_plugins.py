import unittest

from textclinic.plugins import PluginRegistry


class PluginRegistryTests(unittest.TestCase):
    def test_explicit_order_and_independent_registries(self):
        registry = PluginRegistry()
        registry.register("append", lambda text: text + "x")
        registry.register("upper", str.upper)
        self.assertEqual(registry.names, ("append", "upper"))
        self.assertEqual(registry.apply("hello", names=["append", "upper"]), "HELLOX")
        self.assertEqual(registry.apply("hello", names=["upper", "append"]), "HELLOx")
        self.assertEqual(registry.apply("می\u200cروم 👩\u200d💻", names=[]), "می\u200cروم 👩\u200d💻")
        self.assertEqual(PluginRegistry().names, ())

    def test_validation_precedes_any_plugin_execution(self):
        registry = PluginRegistry()
        called = []
        registry.register("record", lambda text: called.append(text) or text)
        with self.assertRaises(KeyError):
            registry.apply("safe", names=["record", "missing"])
        self.assertEqual(called, [])
        with self.assertRaises(ValueError):
            registry.register("record", str.upper)
        with self.assertRaises(ValueError):
            registry.register("not valid", str.upper)
        with self.assertRaises(TypeError):
            registry.register("bad", 123)
        with self.assertRaises(TypeError):
            registry.apply("safe", names="record")

    def test_return_type_and_exception_visible(self):
        registry = PluginRegistry()
        registry.register("not_str", lambda text: None)
        def fail(text):
            raise RuntimeError("plugin failed")
        registry.register("fail", fail)
        with self.assertRaises(TypeError):
            registry.apply("safe", names=["not_str"])
        with self.assertRaisesRegex(RuntimeError, "plugin failed"):
            registry.apply("safe", names=["fail"])
