# Qualtrics Quota Monitor & Slack Notifier

## Project Overview

This tool automates the monitoring of Qualtrics survey quotas. It periodically checks the status of active surveys via the Qualtrics API and posts updates to Slack. The system supports two primary modes of operation:
1.  **Morning Report:** A comprehensive summary of all active quotas, optionally summarized by an LLM.
2.  **Zero-Count Alert:** High-urgency notifications when a specific quota hits its target (0 responses remaining).

The integration also features an optional AI layer (powered by Ollama and Mistral Nemo) to generate executive summaries and "creative" alert messages.

---

## System Architecture

### High-Level Flow

1.  **Configuration Loading**: The system reads `survey_config.csv` to identify active surveys.
2.  **Data Ingestion**: It queries the Qualtrics API for live quota definitions and current counts.
3.  **Processing**:
    *   **Report Mode**: Aggregates all data into a Markdown table.
    *   **Alert Mode**: Compares current values against a local SQLite database (`quota_state.db`) to detect *newly* filled quotas.
4.  **Enrichment (Optional)**: If the `--llm` flag is active, the system sends the raw data to a local Ollama instance to generate natural language summaries.
5.  **Notification**: Formatted messages are sent to a configured Slack Webhook URL.

### Component Diagram

```mermaid
graph TD
    Config[survey_config.csv] -->|Reads| Loader(survey_loader.py)
    Loader -->|Active Surveys| API(qualtrics_api.py)
    API -->|Fetches Quotas| Main(main.py)
    
    Main -->|Report Data| Notifier(slack_notifier.py)
    Main -->|Alert Data| State(state_manager.py)
    State <-->|Read/Write History| DB[(quota_state.db)]
    
    subgraph "Optional AI Layer"
        Main -.->|Raw Text| LLM(llm_processor.py)
        LLM -.->|Prompt| Ollama((Ollama / Mistral))
        Ollama -.->|Summary/Creative Text| LLM
    end
    
    Notifier -->|Webhook| Slack[Slack Channel]
    LLM -->|Enriched Content| Notifier
```

---

## File Descriptions

### Core Logic
*   **`main.py`**: The entry point for the application. Parses command-line arguments (`--mode`, `--config`, `--llm`) and orchestrates the workflow.
*   **`survey_loader.py`**: Handles loading and validation of the CSV configuration. Filters out surveys marked as inactive.

### Data & State
*   **`qualtrics_api.py`**: Contains the logic to authenticate with Qualtrics and normalize the nested JSON response into a flat Pandas DataFrame.
*   **`state_manager.py`**: Manages the local SQLite database (`quota_state.db`). This ensures that users are not spammed with repeated alerts for the same completed quota.

### Integration
*   **`slack_notifier.py`**: Formats the data into Slack-compatible Markdown blocks. Handles the actual HTTP POST to the webhook.
*   **`llm_processor.py`**: A wrapper around the Ollama API. Defines the prompts used for summarizing reports and generating creative alerts.

### Configuration
*   **`survey_config.csv`**: The source of truth for monitoring.
    *   **Columns**: `Opp_Name`, `Qualtrics_API_Token`, `Data_Center_ID`, `Survey_ID`, `Is_Active`

---

## Setup & Usage

### Prerequisites
*   Python 3.8+
*   `pandas`, `requests`
*   (Optional) [Ollama](https://ollama.com/) running locally with the `mistral-nemo` model pulled.

### Environment Variables
*   `SLACK_WEBHOOK_URL`: The URL for the incoming webhook integration in Slack.

### Running the Application

#### 1. Morning Report
Generates a full status report of all quotas.
```bash
python3 main.py --mode report --llm
```

#### 2. Alert Check
Checks for *new* quotas that have hit their limit. Best run on a cron schedule (e.g., every 15 minutes).
```bash
python3 main.py --mode alert
```

#### 3. Using the Shell Script
A helper script `run_report.sh` is provided to set environment variables and run a report in one go.
```bash
./run_report.sh
```
