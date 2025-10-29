## AI 健康助手（Python + Django）

一个基于 Python 与 Django 的心理健康 AI 助手。用户可在登录后与 AI 进行对话，系统会保存聊天记录，并可对近期对话进行心理状态分析与风险评估，同时查看历史评估结果。

### 功能概览
- **账号体系**：注册、登录、登出（Django 认证体系）。
- **聊天对话**：与 AI 助手实时对话，自动保存每轮问答。
- **心理评估**：基于最近对话生成分析报告与风险等级（high/low），并给出简要解释。
- **历史记录**：查看个人历史评估列表与详情。
- **界面样式**：基于 Bootstrap，简洁易用。

### 技术栈
- **后端**：Django 4.2
- **数据库**：SQLite（开发环境默认）
- **AI 模型**：Google Gemini（通过 `google-genai` SDK）
- **前端**：Django Templates + Bootstrap 4

### 目录结构
```
Mental-Health-AI-Assistant/
  └─ django_chatbot/
       ├─ chatbot/                 # 应用：视图、模型、路由
       │   ├─ models.py            # Chat / Evaluation 两个核心模型
       │   ├─ views.py             # 聊天、评估、登录注册等视图
       │   ├─ urls.py              # 应用级 URL
       │   └─ migrations/          # 数据迁移
       ├─ django_chatbot/          # 项目配置
       │   ├─ settings.py          # Django 配置（数据库、模板等）
       │   └─ urls.py              # 项目级 URL：导入 chatbot.urls
       ├─ templates/               # 页面模板（聊天/登录/评估等）
       │   ├─ base.html
       │   ├─ chatbot.html
       │   ├─ login.html / register.html
       │   ├─ evaluation.html / evaluation_history.html / view_evaluation.html
       ├─ requirements.txt         # 依赖
       └─ manage.py
```

### 路由与页面
- `/`：重定向到 `login` 登录页
- `/login/`：登录
- `/register/`：注册
- `/logout/`：登出
- `/chat/`：聊天页（登录后访问），支持发送消息并追加到会话列表
- `/evaluate/`：对最近 20 条对话进行心理分析，生成并展示评估报告
- `/evaluation/history/`：历史评估列表
- `/evaluation/<id>/`：单次评估详情

### 数据模型（简述）
- `Chat(user, message, response, created_at)`：存储用户与 AI 的每轮对话
- `Evaluation(user, analysis, risk, risk_explanation, created_at)`：存储心理评估结果，风险取值 `low`/`high`

### 快速开始（Windows / PowerShell）
1) 进入项目目录
```
cd Mental-Health-AI-Assistant/django_chatbot
```

2) 创建并激活虚拟环境（如已存在可跳过创建）
```
python -m venv venv
venv\Scripts\activate (Windows)
source venv/bin/activate (Mac or Linux)
```

3) 安装依赖
```
pip install -r requirements.txt
```

4) 数据迁移（首次运行或模型变更后）
```
python manage.py migrate
```

5) 运行服务
```
python manage.py runserver
```

6) 打开浏览器访问
```
http://127.0.0.1:8000/
```

> 提示：默认使用 SQLite 数据库，数据文件位于 `django_chatbot/db.sqlite3`。

### 环境变量与安全
- 当前代码中存在硬编码的密钥：
  - Django `SECRET_KEY`（在 `django_chatbot/settings.py`）
  - Google Gemini API Key（在 `chatbot/views.py` 的 `Gemini_api_key`）

强烈建议在生产环境中改为使用环境变量读取，示例：

```python
# django_chatbot/settings.py
import os
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-unsafe")

# chatbot/views.py
import os
Gemini_api_key = os.getenv("GEMINI_API_KEY", "")
```

并在运行前设置：
```powershell
$env:DJANGO_SECRET_KEY = "<your-strong-secret>"
$env:GEMINI_API_KEY   = "<your-gemini-api-key>"
```

此外，`DEBUG=True` 与 `ALLOWED_HOSTS=[]` 仅适用于本地开发。线上必须：
- 设置 `DEBUG=False`
- 配置 `ALLOWED_HOSTS`
- 使用 HTTPS 与反向代理

### 使用说明（基础流程）
1. 访问登录页 `/login/`，如无账号可先在 `/register/` 注册。
2. 登录后进入 `/chat/`，输入消息与 AI 对话；每次对话会保存至 `Chat`。
3. 点击页面右下角的 “Evaluate Mental State” 进行心理评估，生成 `Evaluation`。
4. 在 “View Past Evaluations” 查看历史评估列表，并可进入详情页查看完整分析与风险说明。

### 常见问题（FAQ）
- 无法访问页面或样式异常？请确保已联网（页面引用了 Bootstrap 与 Font Awesome CDN）。
- 评估失败或无结果？请确认已生成近期聊天记录，且有效设置了 `GEMINI_API_KEY`。
- 如何创建超级用户进入 Django admin？
  ```powershell
  python manage.py createsuperuser
  ```

### 开发建议
- 开发前将敏感密钥移至环境变量或 `.env` 文件（搭配 `python-dotenv` 等工具）。
- 为生产部署添加日志、错误监控与更严格的输入校验。
- 将静态文件改为本地托管或使用 CDN，以减少对外部网络依赖。

---
如需进一步功能（量表问卷、更多维度的风险标签、导出报告、国际化 i18n、Docker 部署等），可在此项目基础上扩展实现。