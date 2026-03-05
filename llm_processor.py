import requests
import json
import pandas as pd
from state_manager import calculate_velocity

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen3.5:4b"

def generate_morning_briefing(quotas_df, stalled_data, lagging_data):
    """
    Generates a concise morning briefing. Uses a compact text summary
    instead of raw JSON to keep the prompt small and fast.
    """
    
    # Build a compact text summary instead of dumping full JSON
    lines = []
    if not quotas_df.empty:
        for (opp, survey), group in quotas_df.groupby(['Opp_Name', 'Survey_ID']):
            # Find the Overall quota for this project
            overall_row = group[group['Quota_Name'].str.contains('Overall', case=False, na=False)]
            if not overall_row.empty:
                oc = int(overall_row.iloc[0]['Current_Count'])
                ot = int(overall_row.iloc[0]['Target_Count'])
                lines.append(f"- {opp}: {oc}/{ot} ({round(oc/ot*100)}%)")
            else:
                lines.append(f"- {opp}: multiple quotas in progress")
    
    project_summary = "\n".join(lines) if lines else "No active projects."
    
    stall_summary = "None"
    if stalled_data:
        stall_lines = [f"- {s.get('Quota_Name','?')} in {s.get('Opp_Name','?')}" for s in stalled_data[:5]]
        stall_summary = "\n".join(stall_lines)
    
    lag_summary = "None"
    if lagging_data:
        lag_lines = [f"- {l.get('Quota_Name','?')} in {l.get('Opp_Name','?')}: {l.get('Current_Count','?')}/{l.get('Target_Count','?')}" for l in lagging_data[:5]]
        lag_summary = "\n".join(lag_lines)

    prompt = f"""You are a concise PM assistant. Write a short morning briefing (max 150 words).

Active Projects:
{project_summary}

Stalled (no progress 24h): {stall_summary}
Lagging: {lag_summary}

Format: 1) One-line summary 2) Any action items 3) What's on track. Be direct, no fluff."""
    
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False
    }
    
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=90)
        response.raise_for_status()
        return response.json().get("response", "Unable to generate briefing.")
    except requests.exceptions.Timeout:
        return "Briefing timed out. The LLM took too long to respond. Try again in a moment."
    except Exception as e:
        return f"Error generating briefing: {e}"

def generate_creative_alert(quota_name, survey_id, account_name):
    """
    Generates a celebratory alert when a quota hits zero.
    """
    prompt = f"""
    You are an enthusiastic team assistant. A survey quota has just been MET/FILLED!
    
    Details:
    - Quota: {quota_name}
    - Survey: {survey_id}
    - Account: {account_name}
    
    Write a short, high-energy Slack notification (1-2 sentences). 
    Use emojis (🎉, 🚀, etc.). 
    Make the PM feel good about hitting this milestone.
    """
    
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False
    }
    
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=90)
        response.raise_for_status()
        return response.json().get("response", "Quota met alert!")
    except Exception as e:
        return f"Error generating alert: {e}"

def generate_urgent_incident_alert(stalled_data, lagging_data):
    """
    Generates an urgent alert for stalled or lagging quotas.
    """
    prompt = f"""
    URGENT ALERT: Survey quotas are at risk!
    
    [STALLED QUOTAS - No progress in 24h]
    {json.dumps(stalled_data, indent=2) if stalled_data else "None"}
    
    [LAGGING QUOTAS - Significantly behind]
    {json.dumps(lagging_data, indent=2) if lagging_data else "None"}
    
    Instructions:
    Write a concise, high-priority Slack alert or Desktop Notification text.
    - Use "🚨" or similar urgency.
    - List the specific surveys/quotas at risk.
    - Note their current completion speed (velocity) if available in the text.
    - Suggest immediate action (e.g. "Check recruitment," "Adjust bids").
    - Do NOT summarize healthy projects. Focus ONLY on the problems.
    """
    
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False
    }
    
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=90)
        response.raise_for_status()
        return response.json().get("response", "Urgent Alert!")
    except Exception as e:
        return f"Error generating urgent alert: {e}"


def generate_vendor_email_base(project_data):
    """
    Generates a vendor email using the base template structure.
    project_data should be a dict with 'Opportunity', 'Quotas' (list of quota dicts).
    """
    # Build quota context
    overall = None
    open_quotas = []
    lagging_quotas = []
    
    for q in project_data.get('Quotas', []):
        if q.get('Status') == 'Complete':
            continue
        if 'Overall' in q.get('Name', '') and not q.get('Is_Sub_Quota', False):
            overall = q
        else:
            open_quotas.append(q)
        if q.get('Status') in ('Lagging', 'Stalled'):
            lagging_quotas.append(q)
    
    overall_count = overall['Filled'] if overall else 'N/A'
    overall_remaining = overall['Remaining'] if overall else 'N/A'
    
    quota_lines = "\n".join([
        f"- {q['Name']} - {q['Filled']} / {q['Target']}" for q in open_quotas
    ])
    
    lagging_lines = ""
    if lagging_quotas:
        lagging_lines = "\n".join([
            f"- {q['Name']} - {q['Filled']} / {q['Target']} ({q['Status']})" for q in lagging_quotas
        ])

    prompt = f"""
    You are a professional Project Manager writing a concise email to a sample vendor (panel provider).
    
    Use EXACTLY this structure. Do not add pleasantries or sign-offs beyond what is shown:
    
    ---
    Hi team,

    The survey is currently at {overall_count}, and we need {overall_remaining} more to close fielding. Here are the current open quotas:
    {quota_lines}

    {"We are seeing some quotas lagging behind. Please focus your efforts on these:" if lagging_quotas else ""}
    {lagging_lines if lagging_quotas else ""}
    {"" if not lagging_quotas else ""}
    ---
    
    Rules:
    - Keep the exact structure above. Do NOT add fluff.
    - Use the exact numbers provided.
    - If there are lagging quotas, add a sentence asking vendor to prioritize them.
    - End with "Thanks," on its own line.
    - Do NOT wrap in markdown code blocks.
    """
    
    payload = {"model": MODEL_NAME, "prompt": prompt, "stream": False}
    
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=90)
        response.raise_for_status()
        return response.json().get("response", "Unable to generate email.")
    except Exception as e:
        return f"Error generating vendor email: {e}"


def generate_vendor_email_custom(project_data, selected_quota_names):
    """
    Generates a customized vendor email focusing on user-selected quotas.
    selected_quota_names is a list of quota name strings.
    """
    selected_quotas = [
        q for q in project_data.get('Quotas', [])
        if q.get('Name') in selected_quota_names
    ]
    
    quota_lines = "\n".join([
        f"- {q['Name']} - {q['Filled']} / {q['Target']}" for q in selected_quotas
    ])
    
    prompt = f"""
    You are a professional Project Manager writing a concise email to a sample vendor (panel provider).
    The PM has specifically selected certain quotas they want the vendor to focus on.
    
    Write a short, professional email that:
    1. Opens with "Hi team,"
    2. States that the PM would like the vendor to focus sample delivery on the following quotas.
    3. Lists the quotas with their current fill counts and targets:
    {quota_lines}
    4. Asks the vendor to prioritize these quotas in their sampling efforts.
    5. Ends with "Thanks," on its own line.
    
    Rules:
    - Keep the email SHORT (max 6-8 lines).
    - Use the exact numbers provided.
    - Do NOT wrap in markdown code blocks.
    - Be direct and professional.
    """
    
    payload = {"model": MODEL_NAME, "prompt": prompt, "stream": False}
    
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=90)
        response.raise_for_status()
        return response.json().get("response", "Unable to generate email.")
    except Exception as e:
        return f"Error generating vendor email: {e}"
