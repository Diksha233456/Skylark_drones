# 🚀 Skylark Drones AI Business Intelligence Agent

> An AI-powered Business Intelligence platform that connects directly to **monday.com** using the GraphQL API to provide founder-level insights, operational analytics, and conversational business intelligence.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![Flask](https://img.shields.io/badge/Flask-Web_App-black)
![FastAPI](https://img.shields.io/badge/FastAPI-REST_API-green)
![Groq](https://img.shields.io/badge/Groq-LLM-orange)
![Monday.com](https://img.shields.io/badge/Monday.com-GraphQL-purple)

---

# 📌 Overview

This project was developed as part of the **Skylark Drones Technical Assessment**.

> [!WARNING]
> **SECURITY NOTICE**: Before sharing or committing this repository publicly, please ensure all live API keys (monday.com token, Groq API key) in your local `.env` file are rotated immediately. Do not commit `.env` files to git.

---

# 📌 Overview

- 📈 Deal Funnel Data
- 📋 Work Order Tracker Data

The retrieved data is automatically cleaned, normalized, analyzed, and transformed into executive-level business insights.

The platform provides:

- 📊 Interactive analytics dashboards
- 🤖 AI-powered conversational business assistant
- 💰 Revenue analytics
- 📈 Sales pipeline analysis
- 📂 Project execution monitoring
- 👥 Customer insights
- 🏭 Sector performance comparison
- 📑 Leadership summaries

---

# ✨ Features

- 🔗 Live monday.com GraphQL API integration
- 🤖 AI Business Intelligence Assistant using Groq LLM
- 📊 Executive dashboards with Plotly
- 📈 Sales Pipeline Analytics
- 💰 Revenue & Collection Analytics
- 📂 Work Order Tracking
- 👥 Customer Performance Analysis
- 🏭 Sector Comparison Dashboard
- 🧹 Automatic Data Cleaning & Normalization
- ⚡ In-memory caching for improved performance
- 🔒 Read-only monday.com integration
- 🔄 One-click live data refresh

---

# 🛠 Tech Stack

| Technology | Purpose |
|------------|---------|
| Python | Backend |
| Flask | Web Dashboard |
| FastAPI | REST API |
| monday.com GraphQL API | Data Source |
| Groq LLM | AI Assistant |
| Pandas | Data Processing |
| Plotly | Interactive Charts |
| Jinja2 | HTML Templates |
| HTML/CSS/JavaScript | Frontend |

---

# 🏗 Architecture

```
                 monday.com Boards
                        │
                        ▼
               GraphQL API (Read Only)
                        │
                        ▼
               monday_client.py
                        │
                        ▼
              data_cleaner.py
                        │
                        ▼
               analytics.py
                        │
         ┌──────────────┴──────────────┐
         ▼                             ▼
     llm.py                      Flask Dashboard
         │                             │
         └──────────────┬──────────────┘
                        ▼
                  FastAPI REST API
```

---

# 📊 Dashboard Modules

### 🏠 Executive Dashboard

- KPI Cards
- Revenue Overview
- Collections
- Pipeline Health
- Top Customers
- Recent Work Orders

---

### 🤖 AI Assistant

Ask business questions such as:

- How healthy is our pipeline?
- What is our collection rate?
- Which sectors perform best?
- Show delayed work orders.
- Compare sales and operations.
- Prepare a leadership summary.

---

### 💰 Revenue Dashboard

- Contracted Revenue
- Billed Revenue
- Collections
- Receivables
- Expected Revenue
- Collection Rate

---

### 📈 Pipeline Dashboard

- Open Deals
- Won Deals
- Lost Deals
- Stage Breakdown
- Weighted Pipeline
- Close Probability

---

### 📋 Projects Dashboard

- Active Work Orders
- Completed Projects
- Delayed Work Orders
- Blocked Projects
- Completion Rate

---

### 🏭 Sector Analytics

Compare:

- Revenue
- Pipeline
- Collections
- Projects

Across business sectors.

---

### 👥 Customer Analytics

- Top Customers
- Revenue Contribution
- Work Orders
- Deal Rankings

---

### 📂 Data Explorer

- Data Quality Report
- Raw Deal Data
- Raw Work Orders
- Cleaning Summary

---

# 🚀 Installation

## Clone Repository

```bash
git clone https://github.com/<your-username>/Skylark_drones.git
cd Skylark_drones/business_intelligence_agent
```

## Install Dependencies

```bash
pip install -r requirements.txt
```

---

# ⚙ Environment Variables

Create a `.env` file.

```env
MONDAY_API_TOKEN=

MONDAY_API_URL=https://api.monday.com/v2

DEALS_BOARD_ID=

WORKORDER_BOARD_ID=

GROQ_API_KEY=

GROQ_MODEL=llama-3.3-70b-versatile

CACHE_TTL_SECONDS=300
```

---

# ▶ Running the Project

### Flask Dashboard

```bash
python app.py
```

Dashboard

```
http://localhost:5000
```

---

### FastAPI

```bash
uvicorn api:app --reload
```

Swagger Documentation

```
http://localhost:8000/docs
```

---

# 📡 REST API

| Endpoint | Description |
|-----------|-------------|
| GET /summary | Executive summary |
| GET /pipeline | Sales analytics |
| GET /revenue | Revenue analytics |
| GET /projects | Work order analytics |
| GET /customers | Customer insights |
| GET /sectors | Sector analytics |
| POST /ask | Ask AI |
| POST /export | Export analytics |

---

# 🔒 Security

- Read-only monday.com integration
- API keys stored in `.env`
- Aggregated analytics sent to the LLM
- Raw records never exposed to the AI model
- TTL caching to reduce API usage

---

# 📈 Project Highlights

- ✅ Live monday.com integration
- ✅ Dynamic GraphQL queries
- ✅ AI-powered business intelligence
- ✅ Interactive dashboards
- ✅ Cross-board analytics
- ✅ Real-time data refresh
- ✅ Flask Web UI
- ✅ FastAPI REST service
- ✅ Production-ready architecture

---

# 📄 License

Created as part of the **Skylark Drones Technical Assessment**.