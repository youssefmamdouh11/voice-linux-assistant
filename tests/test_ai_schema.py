import unittest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from ai.parser import parse_and_validate

class TestVoiceCommandParser(unittest.TestCase):

    def setUp(self):
        self.schema_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ai", "intents_schema.json")

    # --- اختبارات الأسبوع الثالث (15 اختبار أساسي) ---
    def test_01_valid_open_app(self):
        data = {"text": "open firefox", "intent": "firefox", "confidence": 0.95, "entities": {"app_name": "firefox"}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "pending")
        self.assertFalse(res["needs_confirmation"])

    def test_02_valid_close_app(self):
        data = {"text": "close vlc", "intent": "close_app", "confidence": 0.90, "entities": {"app_name": "vlc"}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["intent"], "close_app")

    def test_03_valid_time(self):
        data = {"text": "what time is it", "intent": "time", "confidence": 0.98, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertIsNone(res["error_message"])

    def test_04_valid_disk(self):
        data = {"text": "check disk space", "intent": "disk", "confidence": 0.92, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["intent"], "disk")

    def test_05_valid_memory(self):
        data = {"text": "check ram", "intent": "memory", "confidence": 0.91, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["intent"], "memory")

    def test_06_valid_screenshot(self):
        data = {"text": "take screenshot", "intent": "screenshot", "confidence": 0.99, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "pending")

    def test_07_valid_calculator(self):
        data = {"text": "open calculator", "intent": "calculator", "confidence": 0.94, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["intent"], "calculator")

    def test_08_valid_terminal(self):
        data = {"text": "open terminal", "intent": "terminal", "confidence": 0.96, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["intent"], "terminal")

    def test_09_dangerous_delete_file(self):
        data = {"text": "delete test.txt", "intent": "delete_file", "confidence": 0.89, "entities": {"file_name": "test.txt"}}
        res = parse_and_validate(data, self.schema_path)
        self.assertTrue(res["needs_confirmation"])

    def test_10_dangerous_lock_screen(self):
        data = {"text": "lock screen", "intent": "lock_screen", "confidence": 0.97, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertTrue(res["needs_confirmation"])

    def test_11_valid_open_file(self):
        data = {"text": "open notes.txt", "intent": "open_file", "confidence": 0.88, "entities": {"file_name": "notes.txt"}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["intent"], "open_file")

    def test_12_valid_open_folder(self):
        data = {"text": "open downloads", "intent": "open_folder", "confidence": 0.93, "entities": {"folder_name": "Downloads"}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["intent"], "open_folder")

    def test_13_unknown_intent(self):
        data = {"text": "play music on spotify", "intent": "unknown", "confidence": 0.40, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "failed")
        self.assertIsNotNone(res["error_message"])

    def test_14_unlisted_intent_rejected(self):
        data = {"text": "format drive", "intent": "format_disk", "confidence": 0.99, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "failed")

    def test_15_confidence_out_of_bounds(self):
        data = {"text": "open gedit", "intent": "gedit", "confidence": 1.5, "entities": {}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "failed")

    # --- اختبارات الأسبوع الخامس (حالات الحدود Edge Cases) ---
    def test_16_edge_missing_required_keys(self):
        data = {"text": "open terminal", "intent": "terminal"}  # نقص confidence و entities
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "failed")

    def test_17_edge_invalid_entity_key(self):
        data = {"text": "open chrome", "intent": "chrome", "confidence": 0.9, "entities": {"hacker_key": "rm -rf"}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "failed")

    def test_18_edge_wrong_entity_type(self):
        data = {"text": "open app", "intent": "open_app", "confidence": 0.9, "entities": {"app_name": 12345}}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "failed")

    def test_19_edge_null_entities_object(self):
        data = {"text": "time now", "intent": "time", "confidence": 0.9, "entities": None}
        res = parse_and_validate(data, self.schema_path)
        self.assertEqual(res["status"], "failed")

if __name__ == "__main__":
    unittest.main()
