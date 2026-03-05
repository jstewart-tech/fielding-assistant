import sys
import os
import pandas as pd
import json

# Add the project directory to sys.path
sys.path.append('/Users/jstewart/Slack Quota Integration')

from llm_processor import generate_morning_briefing, generate_creative_alert, generate_urgent_incident_alert
from slack_notifier import format_morning_report

def test_briefing():
    print("\n--- Testing LLM Morning Briefing ---")
    
    # Mock quota data
    data = {
        'Opp_Name': ['Project Alpha', 'Project Alpha', 'Beta Test'],
        'Survey_ID': ['SV_123', 'SV_123', 'SV_456'],
        'Quota_Name': ['Gen Pop', 'Teens', 'Desktop Users'],
        'Target_Count': [100, 50, 200],
        'Responses_Remaining': [5, 25, 10],
        'Current_Count': [95, 25, 190]
    }
    df = pd.DataFrame(data)
    
    # Mock Stalls
    stalls = [{
        "Survey_ID": "SV_123",
        "Quota_Name": "Teens",
        "Opp_Name": "Project Alpha",
        "Current_Count": 25,
        "Status": "Stalled"
    }]
    
    # Mock Lags
    lags = [{
        "Survey_ID": "SV_456",
        "Quota_Name": "Desktop Users",
        "Opp_Name": "Beta Test",
        "Percent": 95.0,
        "Leader_Percent": 100.0,
        "Status": "Lagging"
    }]
    
    print("Generating Intelligent Morning Briefing...")
    briefing = generate_morning_briefing(df, stalls, lags)
    print("\n--- LLM Output (Briefing) ---")
    print(briefing)

def test_urgent_alert():
    print("\n--- Testing LLM Urgent Incident Alert ---")
    
    stalls = [{
        "Survey_ID": "SV_999",
        "Quota_Name": "Mobile Users",
        "Opp_Name": "Project Omega",
        "Current_Count": 10,
        "Status": "Stalled"
    }]
    
    lags = []
    
    print("Generating Urgent Alert...")
    alert = generate_urgent_incident_alert(stalls, lags)
    print("\n--- LLM Output (Urgent Alert) ---")
    print(alert)

def test_manual_formatting():
    print("\n--- Testing Manual Report Formatting (Fallback) ---")
    # Reuse data from briefing test
    data = {
        'Opp_Name': ['Project Alpha', 'Project Alpha', 'Beta Test'],
        'Survey_ID': ['SV_123', 'SV_123', 'SV_456'],
        'Quota_Name': ['Gen Pop', 'Teens', 'Desktop Users'],
        'Target_Count': [100, 50, 200],
        'Responses_Remaining': [5, 25, 10],
        'Current_Count': [95, 25, 190]
    }
    df = pd.DataFrame(data)
    
    stalls = [{
        "Survey_ID": "SV_123",
        "Quota_Name": "Teens",
        "Opp_Name": "Project Alpha",
        "Current_Count": 25,
        "Status": "Stalled"
    }]
    
    report = format_morning_report(df, stalls, [])
    print("\n--- Manual Report Output ---")
    print(report)

if __name__ == "__main__":
    test_briefing()
    test_urgent_alert()
    test_manual_formatting()
