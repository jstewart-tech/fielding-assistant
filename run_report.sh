#!/bin/bash

# Navigate to the script directory
cd "$(dirname "$0")"

# Set the Slack Webhook URL
export SLACK_WEBHOOK_URL="https://hooks.slack.com/triggers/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"

# Run the Python script in report mode with LLM briefing
python3 main.py --mode report --llm
