# Local Workspace Rules: SYUKATSU Support (`syukatsu_Support`)

## Global Rule Precedence & Exception Clause

> [!IMPORTANT]
> **Priority Override Directive**:
> These workspace-level rules **STRICTLY TAKE PRECEDENCE** over conflicting global directives (including `<RULE[user_global]>` and the `Python-backup-script` skill).

### 1. Data Protection & Automated Backup Exemption
- **Exception Invariant**:
  This application (`syukatsu_Support`) is a desktop interactive analysis tool interfacing directly with the OpenAI Responses API and Vector Store (`file_search`). Because it stores no user-created transactional data, local databases, or dynamic persistent data requiring preservation, **data protection and automated backup features are explicitly omitted**.
- **Strict Exemption from Global Backup Mandate**:
  - The global "Persistent Data & Automated Backup Mandate" and the `Python-backup-script` skill are **completely exempt** in this repository.
  - **PROHIBITED**: Generating or adding `backup_manager.py`, automated ZIP backup routines, or integrity verification logic (e.g., `testzip()`).
  - **PROHIBITED**: Adding backup-related UI components (e.g., destination folder pickers, backup triggers, status indicators) to `src/ui.py` or any other UI module.
- **Clean Architecture & Lean Codebase**:
  - Keep configuration files under `./data` (`config.json`, `system_prompts.json`, etc.) strictly limited to templates and lightweight settings, maintaining a clean codebase free of backup management overhead.

### 2. Documentation & `README.md` Standards
- **Language Order Override**:
  - Because this application targets almost exclusively Japanese users, `README.md` in this repository **must be written in Japanese first, followed by English** (Japanese → English), overriding any default English-first documentation rules.
- **Mandatory Microsoft Store Badge**:
  - `README.md` **must always include** the following exact Microsoft Store badge snippet:
  ```html
  <script type="module" src="[https://get.microsoft.com/badge/ms-store-badge.bundled.js](https://get.microsoft.com/badge/ms-store-badge.bundled.js)"></script>
  <ms-store-badge
  	productid="9p265rp8b0cd"
  	window-mode="full"
  	theme="auto"
  	size="large"
  	language="ja-jp"
  	animation="on">
  </ms-store-badge>