# System Interfaces Doc# System Interfaces Documentation

## 1. Shared Command Object (AI -> Security -> Execution -> GUI)

The command object follows `ai/intents_schema.json` and `ai/schema_guide.md` and uses these agreed fields:

- `text`: original recognized speech.
- `intent`: predicted intent name.
- `confidence`: confidence from 0.0 to 1.0.
- `entities`: extracted parameters such as `app_name`, `path`, `action`, `target`, or command `output`.
- `status`: `pending`, `executed`, `blocked_security`, `failed`, or `needs_confirmation`.
- `error_message`: error or security-block explanation, otherwise `null`.

## 2. Execution Interface (`execution/executor.py`)

Function: `execute(command)`

- **Input:** the shared command object above.
- **Output:** the same shared fields, with `status` and `error_message` updated to describe the execution result (and `entities["output"]` populated when a system command returns stdout text).
- **Week 2 executor intents:** `open_app`, `close_app`, `time`, `disk`, `memory`, and `screenshot`.
- **Execution rules:** GUI apps in `open_app` are launched non-blocking via `subprocess.Popen(..., shell=False)`, while short-lived commands use `subprocess.run(..., shell=False)`. The executor never uses `shell=True` and never invents a separate response shape.

## 3. Security & Validation Module Interface (`os_security/validator.py`)

**وحدة الحماية والتحقق من الأوامر**:

### 1. نظرة عامة (Overview)
مسؤول عن التحقق من جميع الأوامر المستلمة قبل تنفيذها.

### 2. مواصفات المدخلات والمخرجات (Input & Output Specification)
* **المدخلات (Input):**
  مدخلات الأوامر بتنسيق JSON المعياري المشترك (`text`, `intent`, `confidence`, `entities`, `status`, `error_message`).
* **المخرجات (Output):**
  - الاستجابة عند القبول: تمرير الكائن المشترك للتنفيذ (`status: "pending"` و `error_message: null`).
  - الاستجابة عند الرفض: `status: "blocked_security"` مع توضيح السبب في `error_message`.

### 3. القواعد الأمنية المتبعة (Security Rules)
* استخدام القوائم (`whitelist.json` و `blacklist.json`).
* الحماية ضد (Path Traversal Defense).
* منع تنفيذ أوامر Shell (`shell=False`).
* تسجيل العمليات المرفوضة في `security.log`.

## 4. Scope Boundary

Security validation (`validator.py`) and `command_map.py` integration are handled in Week 3 according to the agreed project plan.umentation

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
