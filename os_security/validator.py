import json
import os
import re

class CommandValidator:
    def __init__(str_self, whitelist_path="whitelist.json", blacklist_path="blacklist.json"):
        str_self.whitelist = str_self._load_json(whitelist_path)
        str_self.blacklist = str_self._load_json(blacklist_path)
        
        # قائمة الرموز الممنوعة للـ Shell Injection
        str_self.forbidden_shell_chars = re.compile(r'[;&|<>`$()]')

    def _load_json(str_self, filepath):
        if os.path.exists(filepath):
            with open(filepath, 'r', encoding='utf-8') as f:
                try:
                    return json.load(f)
                except json.JSONDecodeError:
                    return []
        return []

    def validate(str_self, intent_data):
        """
        تقوم بالتحقق من صحة وأمان الأمر المستلم من الـ Classifier/Parser
        """
        intent = intent_data.get("intent")
        entities = intent_data.get("entities", {})
        target_path = entities.get("path", "")

        # 1. التحقق من وجود الـ Intent في الـ Blacklist
        if intent in str_self.blacklist:
            return {"status": "rejected", "error": "Intent is blacklisted for security reasons."}

        # 2. التحقق من وجود الـ Intent في الـ Whitelist
        if str_self.whitelist and intent not in str_self.whitelist:
            return {"status": "rejected", "error": "Intent is not in the allowed whitelist."}

        # 3. التحقق من المسارات (حماية مجلد الـ Home)
        if target_path:
            expanded_path = os.path.expanduser(target_path)
            home_dir = os.path.expanduser("~")
            
            # منع الخروج عن مجلد الـ Home أو استخدام محاولات التلاعب (..)
            abs_path = os.path.abspath(expanded_path)
            if not abs_path.startswith(home_dir) or ".." in target_path:
                return {"status": "rejected", "error": "Security Alert: Access outside home directory or path traversal detected."}

        # 4. التحقق من رموز الـ Shell الممنوعة في الـ Entities
        for key, value in entities.items():
            if isinstance(value, str) and str_self.forbidden_shell_chars.search(value):
                return {"status": "rejected", "error": f"Security Alert: Forbidden shell characters detected in {key}."}

        return {"status": "approved", "error": None}

# اختبار سريع للـ Validator محلياً
if __name__ == "__main__":
    validator = CommandValidator()
    
    # تجربة أمر آمن
    test_intent = {"intent": "open_app", "entities": {"app_name": "gedit"}}
    print("Test 1:", validator.validate(test_intent))
    
    # تجربة محاولة اختراق (خروج عن الـ Home)
    hack_intent = {"intent": "open_file", "entities": {"path": "../../etc/passwd"}}
    print("Test 2:", validator.validate(hack_intent))
