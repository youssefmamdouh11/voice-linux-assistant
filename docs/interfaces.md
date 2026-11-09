# System Interfaces Documentation

## 1. Security & Validation Module Interface (`os_security/validator.py`)
**المسؤول عن القسم:** رياض فرج عبدالعزيز محمد

### 1. نظرة عامة (Overview)
وحدة الأمان لفحص جميع الأوامر والطلبات للتحقق من سلامتها قبل التنفيذ.

### 2. مواصفات الإدخال والإخراج (Input & Output Specification)
* **الإدخال (Input):**
  يستقبل النظام الأمر بصيغة JSON كالتالي:
  {"intent": "open_file", "entities": {"path": "~/Documents/file.txt"}}

* **الإخراج (Output):**
  - في حال القبول: `{"status": "approved", "error": null}`
  - في حال الرفض: `{"status": "rejected", "error": "Security Alert: Path traversal detected."}`

### 3. القواعد الأمنية المطبقة (Security Rules)
* القوائم البيضاء والسوداء (`whitelist.json` و `blacklist.json`).
* حماية المسارات (Path Traversal Defense).
* الحماية ضد حقن الـ Shell.
* التسجيل المركزي في `security.log`.

### 4. اختبارات الأمان والتحقق (Testing & Verification)
تم اختبار الوحدة عبر 30 محاكاة هجومية في `tests/test_validator.py` بنجاح تام 100%.
