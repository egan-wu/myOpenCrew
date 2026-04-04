# myOpenCrew — ASIC Architecture Team 使用手冊

> 本手冊適用於首次使用的開發者，帶你從零開始安裝環境、設定 API 金鑰，並執行 7 人 ASIC 多智能體設計流程。

---

## 目錄

1. [系統需求](#1-系統需求)
2. [取得專案](#2-取得專案)
3. [安裝 Python 環境](#3-安裝-python-環境)
4. [設定 LLM 後端](#4-設定-llm-後端)
5. [安裝 Python 套件](#5-安裝-python-套件)
6. [設定 API 金鑰](#6-設定-api-金鑰)
7. [執行 Demo](#7-執行-demo)
8. [查看輸出結果](#8-查看輸出結果)
9. [切換 LLM 模型](#9-切換-llm-模型)
10. [自訂設計任務](#10-自訂設計任務)
11. [專案結構說明](#11-專案結構說明)
12. [常見問題排解](#12-常見問題排解)

---

## 1. 系統需求

| 項目 | 最低需求 |
|------|---------|
| 作業系統 | macOS 12+ / Ubuntu 22.04+ |
| Python | 3.11+ |
| 記憶體 | 8 GB（本地模型建議 16 GB+） |
| 磁碟空間 | 5 GB（含 venv 與模型） |
| 網路 | 需能連線至 API（Gemini / Anthropic）或本地 Ollama |

---

## 2. 取得專案

```bash
git clone <your-repo-url>
cd myOpenCrew
```

---

## 3. 安裝 Python 環境

### 方式 A：使用 pyenv（推薦，不需 sudo）

```bash
# 安裝 pyenv
curl https://pyenv.run | bash

# 將以下加入 ~/.zshrc 或 ~/.bashrc，然後重啟 terminal
export PYENV_ROOT="$HOME/.pyenv"
export PATH="$PYENV_ROOT/bin:$PATH"
eval "$(pyenv init -)"

# 安裝 Python 3.11
PYTHON_BUILD_MIRROR_URL="" pyenv install 3.11.9
pyenv local 3.11.9
```

### 方式 B：使用系統 Python（已有 3.11+ 的情況）

```bash
python3 --version   # 確認版本 >= 3.11
```

### 建立虛擬環境

```bash
python3 -m venv venv
source venv/bin/activate      # macOS / Linux
# .\venv\Scripts\activate     # Windows PowerShell
```

> **注意**：往後每次開啟新 terminal，都需要執行 `source venv/bin/activate`。

---

## 4. 設定 LLM 後端

你可以選擇以下兩種方式之一：

### 選項 A：Gemini API（雲端，推薦新手）

無需安裝額外軟體，只需一組 Gemini API 金鑰（免費配額足夠測試）。

1. 前往 [Google AI Studio](https://aistudio.google.com/apikey)
2. 登入並建立 API Key
3. 記下金鑰，[步驟 6](#6-設定-api-金鑰) 會用到

### 選項 B：Ollama 本地模型（離線執行）

適合不想使用雲端服務或需要資料隱私的使用者。

```bash
# 下載並安裝 Ollama（macOS）
curl -L https://github.com/ollama/ollama/releases/latest/download/ollama-darwin.tgz \
  -o /tmp/ollama.tgz
tar -xzf /tmp/ollama.tgz -C /tmp
sudo mv /tmp/ollama /usr/local/bin/ollama

# 啟動 Ollama 服務（保持在背景執行）
ollama serve &

# 下載模型（二擇一）
ollama pull gemma4:latest      # 8B 參數，約 5 GB，速度較快
ollama pull gemma4:31b         # 31B 參數，約 19 GB，品質更好
```

> **提示**：若 Ollama 已在背景運行，`ollama serve` 會出現 port 已佔用訊息，可忽略。

---

## 5. 安裝 Python 套件

```bash
# 確保虛擬環境已啟動
source venv/bin/activate

pip install -r requirements.txt
```

安裝完成後驗證：

```bash
python3 -c "import crewai; print('crewai OK')"
python3 -c "import google.genai; print('google-genai OK')"
```

---

## 6. 設定 API 金鑰

```bash
# 從範本複製
cp .env.example .env
```

用文字編輯器開啟 `.env`，填入你的金鑰：

```dotenv
# Gemini API 金鑰（使用選項 A 時必填）
GEMINI_API_KEY=你的金鑰

# Anthropic API 金鑰（使用 Claude 模型時填入）
ANTHROPIC_API_KEY=你的金鑰

# OpenAI API 金鑰（ChromaDB 向量嵌入用，可選）
OPENAI_API_KEY=你的金鑰
```

> **安全提醒**：`.env` 已加入 `.gitignore`，不會被 commit 至 git。請勿在程式碼中直接寫入金鑰。

---

## 7. 執行 Demo

### 使用 Gemini API（推薦）

```bash
source venv/bin/activate

ASIC_LLM_MODEL=gemini/gemini-2.5-flash python asic_team/run_demo.py
```

### 使用 Ollama 本地模型

```bash
source venv/bin/activate

# gemma4:latest（較快）
python asic_team/run_demo.py

# gemma4:31b（較精準，但耗時 10–30 分鐘）
ASIC_LLM_MODEL=ollama/gemma4:31b python asic_team/run_demo.py
```

### 執行流程說明

程式啟動後，會依序執行三個階段：

```
═══════════════════════════════════════════════════════════════════════
ASIC Architecture Team — Demo (v3: Harness-Driven Loop)
Design : adder_multiplier_8bit
LLM    : gemini/gemini-2.5-flash
Output : ./demo_output/adder_multiplier_8bit
═══════════════════════════════════════════════════════════════════════

─── PHASE 1: Architecture Specification ───
  ✓ spec_v1.0.md written (XXXX bytes)

─── PHASE 2: Simulation Model ───
  [Attempt 1/3]
    Wrote model.py (XXXX bytes)
    ✓ Smoke test PASSED
    ✓ Interface validation PASSED

─── PHASE 3: Verification Suite ───
  [Attempt 1/3]
    Wrote test_suite.py (XXXX bytes)
    ✓ ALL TESTS PASSED
```

若某個階段失敗，harness 會自動將錯誤訊息回饋給 Agent 重試（最多 3 次）。

---

## 8. 查看輸出結果

所有產出檔案位於：

```
demo_output/
└── adder_multiplier_8bit/
    ├── spec_v1.0.md      # 架構規格書（含 REQ 標籤、區塊圖）
    ├── model.py          # Python 模擬模型
    └── test_suite.py     # pytest 驗證套件
```

### 手動執行驗證

```bash
cd demo_output/adder_multiplier_8bit

# 執行模擬模型的 smoke test
../../venv/bin/python3 model.py

# 執行完整 pytest 套件
../../venv/bin/python3 -m pytest test_suite.py -v
```

預期輸出：

```
46 passed in X.XXs
```

---

## 9. 切換 LLM 模型

透過環境變數 `ASIC_LLM_MODEL` 選擇模型：

| 模型 | 環境變數值 | 說明 |
|------|-----------|------|
| Gemini 2.5 Flash | `gemini/gemini-2.5-flash` | 推薦：速度快、品質佳（免費配額） |
| Gemini 2.5 Pro | `gemini/gemini-2.5-pro` | 更強推理能力 |
| Claude Sonnet 4 | `anthropic/claude-sonnet-4-5` | 需 Anthropic API 金鑰 |
| Gemma4 8B (本地) | `ollama/gemma4:latest` | 預設值，離線執行，速度中等 |
| Gemma4 31B (本地) | `ollama/gemma4:31b` | 離線執行，品質較佳但速度慢 |

範例：

```bash
ASIC_LLM_MODEL=anthropic/claude-sonnet-4-5 python asic_team/run_demo.py
```

---

## 10. 自訂設計任務

開啟 `asic_team/run_demo.py`，修改以下兩個變數：

```python
# 輸出目錄名稱
DESIGN_NAME = "my_custom_design"

# 設計需求描述（用自然語言撰寫）
DESIGN_TASK = """\
Design a 16-bit ALU with the following operations:
  ...
"""
```

> **提示**：愈詳細的規格描述，Agent 產出的品質愈好。可參考現有 `DESIGN_TASK` 的格式。

---

## 11. 專案結構說明

```
myOpenCrew/
├── asic_team/
│   ├── run_demo.py          # 主執行程式（v3 Harness-Driven Loop）
│   ├── tools.py             # crewAI 工具定義（WriteFile、RunPython 等）
│   ├── team_config.yaml     # 團隊設定（模型選擇、基礎設施）
│   ├── prompts/             # 7 個 Agent 的角色 Prompt
│   │   ├── system_architect.md
│   │   ├── simulation_engineer.md
│   │   ├── verification_engineer.md
│   │   ├── performance_analyst.md
│   │   ├── knowledge_engineer.md
│   │   ├── test_coordinator.md
│   │   └── orchestrator.md
│   └── schemas/
│       └── message_envelope.yaml   # 跨 Agent 訊息格式定義
├── demo_output/             # 產出檔案（git 忽略）
├── .claude/
│   └── launch.json          # Dev server 啟動設定
├── .env.example             # API 金鑰範本
├── requirements.txt         # Python 套件清單
├── main.py                  # 基本 crewAI 功能測試
└── UserManual.md            # 本文件
```

### 三階段 Pipeline 架構

```
┌─────────────────────────────────────────────────────┐
│              v3 Harness-Driven Pipeline              │
│                                                     │
│  Phase 1: System Architect                          │
│           └─▶ spec_v1.0.md                          │
│                                                     │
│  Phase 2: Simulation Engineer                       │
│           └─▶ model.py (raw code)                   │
│  Harness:  extract → write → smoke test → validate  │
│           └─▶ FAIL? retry up to 3x with error msg   │
│                                                     │
│  Phase 3: Verification Engineer (reads real model.py)│
│           └─▶ test_suite.py (raw code)              │
│  Harness:  extract → write → pytest                 │
│           └─▶ FAIL? retry up to 3x with failures    │
└─────────────────────────────────────────────────────┘
```

---

## 12. 常見問題排解

### ❌ `ImportError: Google Gen AI native provider not available`

```bash
pip install "google-genai>=1.0"
```

### ❌ `Cannot connect to Ollama at localhost:11434`

Ollama 服務未啟動，執行：

```bash
ollama serve
```

若出現 `address already in use`，代表 Ollama 已在背景運行，無需重複啟動。

### ❌ `model.py failed after 3 attempts`

可能原因：
1. **本地小型模型能力不足**（如 gemma4:8B）→ 改用 Gemini 或更大模型
2. **設計需求太複雜或描述不清** → 簡化或補充 `DESIGN_TASK`
3. **API 配額耗盡** → 等候或切換模型

### ❌ `ModuleNotFoundError: No module named 'crewai'`

虛擬環境未啟動：

```bash
source venv/bin/activate
```

### ❌ `GEMINI_API_KEY` 無效或未設定

確認 `.env` 中的金鑰正確，且執行目錄在專案根目錄：

```bash
cat .env | grep GEMINI
python asic_team/run_demo.py   # 從 repo 根目錄執行
```

### ❌ pyenv 安裝 Python 時連線逾時

設定使用官方 python.org 下載來源：

```bash
PYTHON_BUILD_MIRROR_URL="" pyenv install 3.11.9
```

---

## 快速開始摘要

```bash
# 1. 建立環境
git clone <repo> && cd myOpenCrew
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 2. 設定金鑰
cp .env.example .env
echo "GEMINI_API_KEY=你的金鑰" >> .env

# 3. 執行
ASIC_LLM_MODEL=gemini/gemini-2.5-flash python asic_team/run_demo.py

# 4. 查看結果
ls demo_output/adder_multiplier_8bit/
```

---

*本手冊對應版本：v3 Harness-Driven Loop（commit `8beb1c7`）*
