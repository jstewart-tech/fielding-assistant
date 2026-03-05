import requests
import pandas as pd

def send_webhook_message(webhook_url, message_text):
    """
    Sends a formatted message to a Slack webhook.
    
    Args:
        webhook_url (str): The URL of the Slack webhook.
        message_text (str): The message content to send.
    """
    if not webhook_url:
        print("Error: No webhook URL provided.")
        return

    payload = {"message_text": message_text}
    
    try:
        response = requests.post(webhook_url, json=payload)
        response.raise_for_status()
        # print("Message sent successfully.") 
    except requests.exceptions.RequestException as e:
        print(f"Failed to send Slack message: {e}")

def format_morning_report(quotas_df, stalled_quotas=None, lagging_quotas=None):
    """
    Formats the quotas DataFrame into a Markdown string for a morning report.
    Also includes stalled and lagging alerts if provided.
    
    Args:
        quotas_df (pd.DataFrame): DataFrame containing quota information.
        stalled_quotas (list): List of stalled quota dicts.
        lagging_quotas (list): List of lagging quota dicts.
        
    Returns:
        str: Formatted Markdown string.
    """
    if quotas_df.empty:
        return "No active survey quotas found."
    
    report_lines = ["*Morning Quota Report*"]
    
    # 1. Critical Alerts Section (if any)
    if stalled_quotas or lagging_quotas:
        report_lines.append("\n🚨 *CRITICAL ATTENTION NEEDED* 🚨")
        
        if stalled_quotas:
            report_lines.append("\n*Stalled Projects (No progress in 24h):*")
            for s in stalled_quotas:
                report_lines.append(f"- {s['Quota_Name']} (Survey: {s['Survey_ID']})")
                
        if lagging_quotas:
            report_lines.append("\n*Lagging Segments (Significantly behind):*")
            for l in lagging_quotas:
                report_lines.append(f"- {l['Quota_Name']} ({l['Percent']:.1f}% vs Leader {l['Leader_Percent']:.1f}%)")
        
        report_lines.append("\n---")

    # 2. Standard Report
    # Group by Opp_Name, then Survey_ID
    # We sort values first to ensure grouping works nicely in iteration or if we used groupby
    quotas_df = quotas_df.sort_values(by=['Opp_Name', 'Survey_ID'])
    
    current_account = None
    current_survey = None
    
    for _, row in quotas_df.iterrows():
        account = row.get('Opp_Name', 'Unknown Opportunity')
        survey = row.get('Survey_ID', 'Unknown Survey')
        quota_name = row.get('Quota_Name', 'Unknown Quota')
        target = row.get('Target_Count', 0)
        remaining = row.get('Responses_Remaining', 0)
        current = row.get('Current_Count', 0)
        
        # Add Account Header if it changes
        if account != current_account:
            report_lines.append(f"\n*{account}*")
            current_account = account
            current_survey = None # Reset survey when account changes
            
        # Add Survey Sub-header if it changes
        if survey != current_survey:
            report_lines.append(f"Survey: `{survey}`")
            current_survey = survey
            
        # Add Quota Item
        report_lines.append(f"- {quota_name}: {current} collected, {remaining} remaining (Target: {target})")
        
    return "\n".join(report_lines)

def format_milestone_alerts(alerts_df):
    """
    Formats a DataFrame of newly reached milestones into a high-urgency alert string.
    
    Args:
        alerts_df (pd.DataFrame): DataFrame containing quotas and their new milestone.
        
    Returns:
        str: Formatted alert string, or None if no alerts.
    """
    if alerts_df.empty:
        return None
        
    alert_lines = []
    
    for _, row in alerts_df.iterrows():
        quota_name = row.get('Quota_Name', 'Unknown Quota')
        survey_id = row.get('Survey_ID', 'Unknown Survey')
        account_name = row.get('Opp_Name', 'Unknown Opportunity')
        milestone = row.get('Milestone_Reached', 0.0)
        
        pct_str = f"{int(milestone * 100)}%"
        
        alert_msg = f"🎯 **MILESTONE REACHED: {pct_str}** 🎯\n"
        alert_msg += f"**Quota:** {quota_name}\n"
        alert_msg += f"**Survey:** {survey_id}\n"
        alert_msg += f"**Opportunity:** {account_name}\n"
        
        if milestone == 1.0:
            alert_msg += "✅ This quota is now full!\n"
            # We can add an interactive-style prompt here
            alert_msg += "👉 [ Draft Client Update ]\n"
            
        alert_msg += "--------------------------------"
        
        alert_lines.append(alert_msg)
        
    return "\n".join(alert_lines)

def format_velocity_alerts(alerts_list):
    """
    Formats a list of velocity drop-off alerts into a warning string.
    """
    if not alerts_list:
        return None
        
    alert_lines = ["📉 **VELOCITY WARNING** 📉"]
    
    for alert in alerts_list:
        quota_name = alert.get('Quota_Name', 'Unknown')
        survey_id = alert.get('Survey_ID', 'Unknown')
        drop = alert.get('Drop_Percentage', 0)
        old_v = alert.get('Old_Velocity', 0)
        new_v = alert.get('Recent_Velocity', 0)
        
        msg = f"- **{quota_name}** ({survey_id}): Velocity dropped by {drop}%. "
        msg += f"(Was {old_v} completes/day, now {new_v} completes/day)"
        alert_lines.append(msg)
        
    return "\n".join(alert_lines) + "\n--------------------------------"

def format_deadline_alerts(alerts_list):
    """
    Formats a list of deadline risk alerts into a warning string.
    """
    if not alerts_list:
        return None
        
    alert_lines = ["⚠️ **DEADLINE RISK** ⚠️"]
    
    for alert in alerts_list:
        quota_name = alert.get('Quota_Name', 'Unknown')
        survey_id = alert.get('Survey_ID', 'Unknown')
        proj_date = alert.get('Projected_Date', 'Unknown')
        deadline = alert.get('Target_End_Date', 'Unknown')
        
        msg = f"- **{quota_name}** ({survey_id}): Projected to finish on {proj_date} "
        msg += f"(Target End Date is {deadline})"
        alert_lines.append(msg)
        
    return "\n".join(alert_lines) + "\n--------------------------------"

def format_weekly_report(quotas_df, stalled_quotas=None, lagging_quotas=None):
    """
    Formats the quotas DataFrame into a Markdown string for an end-of-week summary.
    """
    if quotas_df.empty:
        return "No active survey quotas found for the end-of-week summary."
        
    report_lines = ["📅 **END OF WEEK SUMMARY** 📅", "Here is where your projects stand heading into the weekend.\n"]
    
    # Critical Alerts Outline
    if stalled_quotas or lagging_quotas:
        report_lines.append("⚠️ *Projects Needing Attention Before Weekend:*")
        if stalled_quotas:
            report_lines.append("  - **Stalled:** " + ", ".join([s['Quota_Name'] for s in stalled_quotas]))
        if lagging_quotas:
            report_lines.append("  - **Lagging:** " + ", ".join([l['Quota_Name'] for l in lagging_quotas]))
        report_lines.append("\n---")
        
    quotas_df = quotas_df.sort_values(by=['Opp_Name', 'Survey_ID'])
    
    current_account = None
    
    for _, row in quotas_df.iterrows():
        account = row.get('Opp_Name', 'Unknown Opportunity')
        survey = row.get('Survey_ID', 'Unknown')
        quota_name = row.get('Quota_Name', 'Unknown')
        target = row.get('Target_Count', 0)
        remaining = row.get('Responses_Remaining', 0)
        current = row.get('Current_Count', 0)
        
        if account != current_account:
            report_lines.append(f"\n*{account}* (Survey ID: `{survey}`)")
            current_account = account
            
        pct = round(current / target * 100) if target > 0 else 0
        status = "✅ Complete" if remaining <= 0 else f"{pct}%"
        
        report_lines.append(f"- {quota_name}: {current}/{target} [{status}]")
        
    report_lines.append("\nHave a great weekend!")
    return "\n".join(report_lines)

