import argparse
import os
import sys
import pandas as pd
from survey_loader import load_survey_config
from qualtrics_api import fetch_all_quotas
from state_manager import (
    get_new_zero_alerts, 
    log_quota_history, 
    get_all_stalls, 
    get_stalled_alerts,
    get_all_lags, 
    get_lagging_alerts
)
from slack_notifier import send_webhook_message, format_morning_report, format_zero_alerts
from llm_processor import generate_morning_briefing, generate_creative_alert, generate_urgent_incident_alert

# Configuration
DEFAULT_CONFIG_FILE = 'survey_config.csv'
SLACK_WEBHOOK_URL = os.environ.get('SLACK_WEBHOOK_URL')

def main():
    parser = argparse.ArgumentParser(description="Qualtrics Quota Monitor & Slack Notifier")
    parser.add_argument('--mode', choices=['report', 'alert'], required=True, 
                        help="Mode of operation: 'report' for full status, 'alert' for new zero notifications.")
    parser.add_argument('--config', default=DEFAULT_CONFIG_FILE, help="Path to survey configuration CSV.")
    parser.add_argument('--llm', action='store_true', help="Enable LLM-powered summaries and alerts.")
    
    args = parser.parse_args()
    
    # 1. Load Configuration
    print(f"Loading configuration from {args.config}...")
    try:
        config_df = load_survey_config(args.config)
        print(f"Loaded {len(config_df)} active survey configurations.")
    except FileNotFoundError:
        print(f"Error: Configuration file '{args.config}' not found.")
        sys.exit(1)
    except Exception as e:
        print(f"Error loading configuration: {e}")
        sys.exit(1)

    # 2. Fetch Current Quotas
    print("Fetching current quota data from Qualtrics API...")
    try:
        quotas_df = fetch_all_quotas(config_df)
        print(f"Retrieved {len(quotas_df)} quota records.")
    except Exception as e:
        print(f"Error fetching quotas: {e}")
        sys.exit(1)

    # 3. Log History (Essential for trend analysis)
    print("Logging quota history...")
    log_quota_history(quotas_df)

    # 4. Handle Modes
    if args.mode == 'report':
        print("Generating Morning Report...")
        
        # Get comprehensive lists (read-only) for both LLM and standard report
        all_stalls = get_all_stalls(quotas_df)
        all_lags = get_all_lags(quotas_df)
        
        if args.llm:
            print("Generating Intelligent Morning Briefing...")
            final_message = generate_morning_briefing(quotas_df, all_stalls, all_lags)
        else:
            final_message = format_morning_report(quotas_df, all_stalls, all_lags)

        if SLACK_WEBHOOK_URL:
            print("Sending report to Slack...")
            send_webhook_message(SLACK_WEBHOOK_URL, final_message)
            print("Report sent.")
        else:
            print("Warning: SLACK_WEBHOOK_URL environment variable not set. Printing report to console instead:")
            print("\n" + "="*40)
            print(final_message)
            print("="*40 + "\n")

    elif args.mode == 'alert':
        print("Checking for alerts (Zero-count, Stalls, Lags)...")
        
        # 1. Zero Alerts (Existing logic)
        new_zero_alerts_df = get_new_zero_alerts(quotas_df)
        
        # 2. Stalled & Lagging Alerts (New logic - uses throttling)
        new_stalls = get_stalled_alerts(quotas_df)
        new_lags = get_lagging_alerts(quotas_df)
        
        has_alerts = not new_zero_alerts_df.empty or new_stalls or new_lags
        
        if has_alerts:
            print("Found new alerts!")
            alert_messages = []

            # Handle Zero Alerts
            if not new_zero_alerts_df.empty:
                if args.llm:
                    for _, row in new_zero_alerts_df.iterrows():
                        msg = generate_creative_alert(
                            row.get('Quota_Name'), 
                            row.get('Survey_ID'), 
                            row.get('Opp_Name')
                        )
                        alert_messages.append(msg)
                else:
                    alert_messages.append(format_zero_alerts(new_zero_alerts_df))
            
            # Handle Urgent Incidents (Stalls/Lags)
            if new_stalls or new_lags:
                if args.llm:
                    incident_msg = generate_urgent_incident_alert(new_stalls, new_lags)
                    alert_messages.append(incident_msg)
                else:
                    # Fallback text format for stalls/lags if LLM is off
                    lines = ["🚨 **URGENT ALERTS** 🚨"]
                    if new_stalls:
                        lines.append("\n**Stalled Quotas (No progress in 24h):**")
                        for s in new_stalls:
                            lines.append(f"- {s['Quota_Name']} (Survey: {s['Survey_ID']})")
                    if new_lags:
                        lines.append("\n**Lagging Quotas (Significantly behind):**")
                        for l in new_lags:
                            lines.append(f"- {l['Quota_Name']} ({l['Percent']:.1f}% vs Leader {l['Leader_Percent']:.1f}%)")
                    alert_messages.append("\n".join(lines))

            final_alert_text = "\n\n".join(alert_messages)
            
            if SLACK_WEBHOOK_URL:
                print("Sending alerts to Slack...")
                send_webhook_message(SLACK_WEBHOOK_URL, final_alert_text)
                print("Alerts sent.")
            else:
                print("Warning: SLACK_WEBHOOK_URL environment variable not set. Printing alerts to console instead:")
                print("\n" + "!"*40)
                print(final_alert_text)
                print("!"*40 + "\n")
        else:
            print("No new alerts found.")

if __name__ == "__main__":
    main()
