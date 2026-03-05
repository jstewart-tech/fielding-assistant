# Slack Quota Integration

This project monitors Qualtrics survey quotas and sends updates to Slack.

For detailed documentation, including architecture diagrams and usage instructions, please see [documentation/SYSTEM_OVERVIEW.md](documentation/SYSTEM_OVERVIEW.md).

## Quick Start

1.  **Configure**: Edit `survey_config.csv` with your survey details.
2.  **Run Report**:
    ```bash
    python3 main.py --mode report
    ```
