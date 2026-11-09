import json
import os
import re
import logging

# إعداد نظام الـ Logging لتسجيل الأوامر المرفوضة تلقائياً في ملف security.log
logging.basicConfig(
    filename='security.log',
    level=logging.WARNING,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

class CommandValidator:
    def __init__(self, whitelist_path="os_security/whitelist.json", blacklist_path="os_security/blacklist.json"):
        self.whitelist = self._load_json(whitelist_path)
        self.blacklist = self._load_json(blacklist_path)
        
        # قائمة الرموز الممنوعة للـ Shell Injection
        self.forbidden_shell_chars = re.compile(r'[;&|<>`$()]')

    def _load_json(self, filepath):
        if os.path.exists(filepath):
            with open(filepath, 'r', encoding='utf-8') as f:
                try:
                    return json.load(f)
                except json.JSONDecodeError:
                    return []
        return []

    def validate(self, intent_data):
        """
        التحقق من صحة وأمان الأمر الوارد من الـ Classifier وتسجيل المخالفات في الـ Log
        """
        intent = intent_data.get("intent")
        entities = intent_data.get("entities", {})
        target_path = entities.get("path", "")

        # 1. التحقق من الـ Blacklist
        if intent in self.blacklist:
            error_msg = f"Intent '{intent}' is blacklisted for security reasons."
            self._log_and_reject(intent_data, error_msg)
            return {"status": "rejected", "error": error_msg}

        # 2. التحقق من الـ Whitelist
        if self.whitelist and intent not in self.whitelist:
            error_msg = f"Intent '{intent}' is not in the allowed whitelist."
            self._log_and_reject(intent_data, error_msg)
            return {"status": "rejected", "error": error_msg}

        # 3. حماية مجلد الـ Home (Path Traversal)
        if target_path:
            expanded_path = os.path.expanduser(target_path)
            home_dir = os.path.expanduser("~")
            abs_path = os.path.abspath(expanded_path)
            
            if not abs_path.startswith(home_dir) or ".." in target_path:
                error_msg = f"Security Alert: Path traversal or access outside home detected in '{target_path}'."
                self._log_and_reject(intent_data, error_msg)
                return {"status": "rejected", "error": error_msg}

        # 4. الحماية ضد رموز الـ Shell الممنوعة
        for key, value in entities.items():
            if isinstance(value, str) and self.forbidden_shell_chars.search(value):
                error_msg = f"Security Alert: Forbidden shell characters detected in entity '{key}'."
                self._log_and_reject(intent_data, error_msg)
                return {"status": "rejected", "error": error_msg}

        # إذا اجتاز كافة الاختبارات بنجاح
        return {"status": "approved", "error": None}

    def _log_and_reject(self, intent_data, error_msg):
        """
        دالة داخلية لتسجيل الأمر المرفوض في سجلات الأمان
        """
        logging.warning(f"Blocked Intent Data: {intent_data} | Reason: {error_msg}")
