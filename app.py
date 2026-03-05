import os
import json
import random
import uvicorn
import pandas as pd
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional
from contextlib import asynccontextmanager

from survey_loader import load_survey_config
from qualtrics_api import fetch_all_quotas
from state_manager import (
    log_quota_history, 
    get_all_stalls, 
    get_all_lags, 
    get_stalled_alerts,
    get_lagging_alerts,
    get_new_milestone_alerts,
    get_velocity_alerts,
    get_deadline_warnings,
    calculate_velocity,
    get_hidden_quotas,
    hide_quota,
    unhide_quota,
    get_quota_counts_at_date
)
from slack_notifier import format_morning_report, format_milestone_alerts, format_velocity_alerts, format_deadline_alerts, format_weekly_report
from desktop_notifier import send_mac_notification, extract_titles_for_notification
from llm_processor import (
    generate_morning_briefing, generate_urgent_incident_alert, generate_creative_alert,
    generate_vendor_email_base, generate_vendor_email_custom
)
from scheduler import start_scheduler, stop_scheduler, schedule_job, schedule_smart_job, schedule_weekly_job

# Configuration
DEFAULT_CONFIG_FILE = 'survey_config.csv'
LLM_ENABLED = False  # Disabled temporarily to prioritize deterministic alerts

def run_report_task():
    print("Running scheduled report task...")
    try:
        config_df = load_survey_config(DEFAULT_CONFIG_FILE)
        quotas_df = fetch_all_quotas(config_df)
        log_quota_history(quotas_df)
        
        all_stalls = get_all_stalls(quotas_df)
        all_lags = get_all_lags(quotas_df)
        
        if LLM_ENABLED:
            final_message = generate_morning_briefing(quotas_df, all_stalls, all_lags)
        else:
            final_message = format_morning_report(quotas_df, all_stalls, all_lags)
            
        # Send native macOS notification
        title_summary = extract_titles_for_notification(final_message)
        send_mac_notification("Morning Briefing", title_summary)
            
    except Exception as e:
        print(f"Error in scheduled report task: {e}")

def run_alert_task():
    print("Running scheduled alert task...")
    try:
        config_df = load_survey_config(DEFAULT_CONFIG_FILE)
        quotas_df = fetch_all_quotas(config_df)
        
        new_milestones_df = get_new_milestone_alerts(quotas_df)
        new_velocity_alerts = get_velocity_alerts(quotas_df)
        new_deadline_warnings = get_deadline_warnings(quotas_df, config_df)
        new_stalls = get_stalled_alerts(quotas_df)
        new_lags = get_lagging_alerts(quotas_df)
        
        has_alerts = not new_milestones_df.empty or new_stalls or new_lags or new_velocity_alerts or new_deadline_warnings
        
        if has_alerts:
            alert_messages = []
            
            if not new_milestones_df.empty:
                alert_messages.append(format_milestone_alerts(new_milestones_df))
                    
            if new_velocity_alerts:
                alert_messages.append(format_velocity_alerts(new_velocity_alerts))
                
            if new_deadline_warnings:
                alert_messages.append(format_deadline_alerts(new_deadline_warnings))
            
            if new_stalls or new_lags:
                lines = ["🚨 **URGENT ALERTS** 🚨"]
                if new_stalls:
                    lines.append("\n**Stalled Quotas:**")
                    for s in new_stalls:
                        lines.append(f"- {s['Quota_Name']}")
                if new_lags:
                    lines.append("\n**Lagging Quotas:**")
                    for l in new_lags:
                        lines.append(f"- {l['Quota_Name']}")
                alert_messages.append("\n".join(lines))
                    
            full_alert = "\n\n".join(filter(None, alert_messages))
            if full_alert.strip():
                title_summary = extract_titles_for_notification(full_alert)
                send_mac_notification("🚨 Urgent Mission Control Alert", title_summary)
                
    except Exception as e:
        print(f"Error in scheduled alert task: {e}")

def run_weekly_report_task():
    print("Running scheduled weekly report task...")
    try:
        config_df = load_survey_config(DEFAULT_CONFIG_FILE)
        quotas_df = fetch_all_quotas(config_df)
        
        all_stalls = get_all_stalls(quotas_df)
        all_lags = get_all_lags(quotas_df)
        
        final_message = format_weekly_report(quotas_df, all_stalls, all_lags)
            
        title_summary = extract_titles_for_notification(final_message)
        send_mac_notification("Weekly Digest", title_summary)
            
    except Exception as e:
        print(f"Error in scheduled weekly report task: {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup defaults
    start_scheduler()
    schedule_job(run_report_task, hours=24) # Morning report
    schedule_smart_job(run_alert_task)  # Smart polling: 30min business hrs, 2hr off-hrs
    schedule_weekly_job(run_weekly_report_task, day_of_week='fri', hour=16, minute=0) # Friday 4 PM
    yield
    # Shutdown defaults
    stop_scheduler()

app = FastAPI(lifespan=lifespan)

# Ensure static directory exists to avoid errors on startup
static_dir = os.path.join(os.path.dirname(__file__), "static")
if not os.path.exists(static_dir):
    os.makedirs(static_dir)

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def serve_index():
    return FileResponse(os.path.join("static", "index.html"))

# --- Project Management Endpoints ---

class SurveyProject(BaseModel):
    Opp_Name: str
    Qualtrics_API_Token: str
    Data_Center_ID: str
    Survey_ID: str
    Target_End_Date: Optional[str] = None

@app.get("/api/projects")
def get_projects():
    """Returns all projects from the configuration file."""
    if not os.path.exists(DEFAULT_CONFIG_FILE):
        return {"projects": []}
    
    try:
        df = pd.read_csv(DEFAULT_CONFIG_FILE)
        # Convert NaN to None for JSON serialization
        import numpy as np
        df = df.replace({np.nan: None})
        return {"projects": df.to_dict(orient="records")}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.post("/api/projects")
def add_project(project: SurveyProject):
    """Adds a new project to the configuration file."""
    new_row = {
        "Opp_Name": project.Opp_Name,
        "Qualtrics_API_Token": project.Qualtrics_API_Token,
        "Data_Center_ID": project.Data_Center_ID,
        "Survey_ID": project.Survey_ID,
        "Is_Active": True,
        "Target_End_Date": project.Target_End_Date
    }
    
    if os.path.exists(DEFAULT_CONFIG_FILE):
        df = pd.read_csv(DEFAULT_CONFIG_FILE)
        # Check if survey already exists
        if project.Survey_ID in df['Survey_ID'].values:
            raise HTTPException(status_code=400, detail="Survey ID already exists.")
        
        df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    else:
        df = pd.DataFrame([new_row])
        
    df.to_csv(DEFAULT_CONFIG_FILE, index=False)
    return {"message": "Project added successfully"}

@app.post("/api/projects/{survey_id}/toggle")
def toggle_project(survey_id: str):
    """Toggles the active state of a project."""
    if not os.path.exists(DEFAULT_CONFIG_FILE):
        raise HTTPException(status_code=404, detail="Config file not found.")
        
    df = pd.read_csv(DEFAULT_CONFIG_FILE)
    if survey_id not in df['Survey_ID'].values:
        raise HTTPException(status_code=404, detail="Survey ID not found.")
        
    # Toggle boolean (handle strings like "TRUE" or actual booleans)
    current_status = df.loc[df['Survey_ID'] == survey_id, 'Is_Active'].iloc[0]
    
    if isinstance(current_status, str):
        new_status = False if current_status.upper() == 'TRUE' else True
    else:
        new_status = not current_status
        
    # Initialize column if it doesn't exist
    if 'Deactivated_At' not in df.columns:
        df['Deactivated_At'] = None
        
    df.loc[df['Survey_ID'] == survey_id, 'Is_Active'] = new_status
    if not new_status:
        df.loc[df['Survey_ID'] == survey_id, 'Deactivated_At'] = datetime.now().isoformat()
    else:
        df.loc[df['Survey_ID'] == survey_id, 'Deactivated_At'] = None
        
    df.to_csv(DEFAULT_CONFIG_FILE, index=False)
    return {"message": f"Project active state toggled to {new_status}"}

class ProjectEdit(BaseModel):
    Target_End_Date: Optional[str] = None

@app.post("/api/projects/{survey_id}/edit")
def edit_project(survey_id: str, edit_data: ProjectEdit):
    """Edits a project's details (e.g., Target_End_Date)."""
    if not os.path.exists(DEFAULT_CONFIG_FILE):
        raise HTTPException(status_code=404, detail="Config file not found.")
        
    df = pd.read_csv(DEFAULT_CONFIG_FILE)
    if survey_id not in df['Survey_ID'].values:
        raise HTTPException(status_code=404, detail="Survey ID not found.")
        
    if 'Target_End_Date' not in df.columns:
        df['Target_End_Date'] = None
        
    df.loc[df['Survey_ID'] == survey_id, 'Target_End_Date'] = edit_data.Target_End_Date
    df.to_csv(DEFAULT_CONFIG_FILE, index=False)
    return {"message": "Project updated successfully"}

@app.delete("/api/projects/{survey_id}")
def delete_project(survey_id: str):
    """Removes a project completely."""
    if not os.path.exists(DEFAULT_CONFIG_FILE):
        raise HTTPException(status_code=404, detail="Config file not found.")
        
    df = pd.read_csv(DEFAULT_CONFIG_FILE)
    if survey_id not in df['Survey_ID'].values:
        raise HTTPException(status_code=404, detail="Survey ID not found.")
        
    df = df[df['Survey_ID'] != survey_id]
    df.to_csv(DEFAULT_CONFIG_FILE, index=False)
    return {"message": "Project deleted successfully"}


# --- Telemetry & Action Endpoints ---


@app.get("/api/status")
def get_status():
    """
    Returns the current status of all surveyed quotas formatted for the frontend dashboard.
    """
    try:
        if not os.path.exists(DEFAULT_CONFIG_FILE):
             return {"projects": []}
        
        config_df = load_survey_config(DEFAULT_CONFIG_FILE)
        if config_df.empty:
             return {"projects": []}
        
        quotas_df = fetch_all_quotas(config_df)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

    projects = []
    if not quotas_df.empty:
        # Load stalls and lags to decorate the status
        all_stalls_list = get_all_stalls(quotas_df)
        all_lags_list = get_all_lags(quotas_df)
        
        stalled_keys = {(s['Survey_ID'], s['Quota_Name']) for s in all_stalls_list}
        lagging_keys = {(l['Survey_ID'], l['Quota_Name']) for l in all_lags_list}
        hidden_keys = get_hidden_quotas()

        for (opp, survey), group in quotas_df.groupby(['Opp_Name', 'Survey_ID']):
            project_info = {
                "Opportunity": str(opp),
                "Survey_ID": str(survey),
                "Attention_Score": 0,
                "Quotas": []
            }
            
            for _, row in group.iterrows():
                q_name = str(row['Quota_Name'])
                s_id = str(row['Survey_ID'])
                is_hidden = (s_id, q_name) in hidden_keys
                
                status = "Active"
                score_add = 0
                if int(row['Responses_Remaining']) <= 0:
                     status = "Complete"
                elif not is_hidden and (s_id, q_name) in stalled_keys:
                     status = "Stalled"
                     score_add += 10
                elif not is_hidden and (s_id, q_name) in lagging_keys:
                     status = "Lagging"
                     score_add += 5
                     
                vel_data = calculate_velocity(s_id, q_name, int(row['Current_Count']), int(row['Target_Count']))
                
                project_info["Attention_Score"] = project_info.get("Attention_Score", 0) + score_add

                project_info["Quotas"].append({
                    "Name": q_name,
                    "Target": int(row['Target_Count']),
                    "Filled": int(row['Current_Count']),
                    "Remaining": int(row['Responses_Remaining']),
                    "Status": status,
                    "Is_Sub_Quota": bool(row.get('Is_Sub_Quota', False)),
                    "Parent_Quota": str(row.get('Parent_Quota', '')) if pd.notnull(row.get('Parent_Quota')) else None,
                    "Velocity_Score": vel_data['velocity_per_hour'],
                    "Estimated_Completion": vel_data['estimated_days_remaining'],
                    "Is_Hidden": is_hidden
                })
            projects.append(project_info)
    
    # Sort projects by Attention Score (highest first)
    projects.sort(key=lambda p: p.get("Attention_Score", 0), reverse=True)
    return {"projects": projects}

@app.post("/api/trigger/report")
def trigger_report(background_tasks: BackgroundTasks):
    background_tasks.add_task(run_report_task)
    return {"message": "Report generation executed in the background."}

@app.post("/api/trigger/alert")
def trigger_alert(background_tasks: BackgroundTasks):
    background_tasks.add_task(run_alert_task)
    return {"message": "Alert check executing in the background."}


class QuotaHideRequest(BaseModel):
    survey_id: str
    quota_name: str

@app.post("/api/quotas/hide")
def api_hide_quota(req: QuotaHideRequest):
    hide_quota(req.survey_id, req.quota_name)
    return {"message": f"Quota '{req.quota_name}' hidden."}

@app.post("/api/quotas/unhide")
def api_unhide_quota(req: QuotaHideRequest):
    unhide_quota(req.survey_id, req.quota_name)
    return {"message": f"Quota '{req.quota_name}' unhidden."}


@app.get("/api/summary")
def get_summary():
    """Generates a static morning summary from live quota data — no LLM needed."""
    try:
        config_df = load_survey_config(DEFAULT_CONFIG_FILE)
        if config_df.empty:
            return {"summary": "No active projects configured. Open Settings to add a project."}
        quotas_df = fetch_all_quotas(config_df)
        if quotas_df.empty:
            return {"summary": "No quota data available yet. Click 'Sync Data' first."}
        
        stalled_data = get_all_stalls(quotas_df)
        lagging_data = get_all_lags(quotas_df)
        hidden_keys = get_hidden_quotas()
        
        # Filter out hidden quotas from alerts
        stalled_data = [s for s in stalled_data if (s.get('Survey_ID'), s.get('Quota_Name')) not in hidden_keys]
        lagging_data = [l for l in lagging_data if (l.get('Survey_ID'), l.get('Quota_Name')) not in hidden_keys]
        
        # Build project summary lines
        project_lines = []
        for (opp, survey), group in quotas_df.groupby(['Opp_Name', 'Survey_ID']):
            overall = group[group['Quota_Name'].str.contains('Overall', case=False, na=False)]
            if not overall.empty:
                filled = int(overall.iloc[0]['Current_Count'])
                target = int(overall.iloc[0]['Target_Count'])
                pct = round(filled / target * 100) if target > 0 else 0
                remaining = target - filled
                project_lines.append(f"• {opp}: {filled}/{target} ({pct}%) — {remaining} remaining")
            else:
                total_filled = int(group['Current_Count'].sum())
                total_target = int(group['Target_Count'].sum())
                project_lines.append(f"• {opp}: {total_filled}/{total_target} total across {len(group)} quotas")
        
        # Build alerts
        stall_lines = []
        for s in stalled_data:
            stall_lines.append(f"  ⚠️ {s.get('Quota_Name', '?')} in {s.get('Opp_Name', '?')} — no progress in 24h")
        
        lag_lines = []
        for l in lagging_data:
            lag_lines.append(f"  📉 {l.get('Quota_Name', '?')} in {l.get('Opp_Name', '?')}: {l.get('Current_Count', '?')}/{l.get('Target_Count', '?')}")
        
        # Assemble summary
        summary = "📊 PROJECT STATUS\n"
        summary += "\n".join(project_lines)
        
        if stall_lines:
            summary += "\n\n🚨 STALLED QUOTAS (Action Required)\n"
            summary += "\n".join(stall_lines)
        
        if lag_lines:
            summary += "\n\n📉 LAGGING QUOTAS (Monitor Closely)\n"
            summary += "\n".join(lag_lines)
        
        if not stall_lines and not lag_lines:
            summary += "\n\n✅ All quotas are progressing normally. No action items."
        
        return {"summary": summary}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


class VendorEmailRequest(BaseModel):
    survey_id: str
    template_type: str  # "base" or "custom"
    selected_quotas: list = []


@app.post("/api/vendor-email")
def generate_vendor_email(req: VendorEmailRequest):
    """Generates a vendor email using static templates with live data — no LLM needed."""
    try:
        config_df = load_survey_config(DEFAULT_CONFIG_FILE)
        quotas_df = fetch_all_quotas(config_df)
        
        if quotas_df.empty:
            return {"email": "No data available."}
        
        survey_quotas = quotas_df[quotas_df['Survey_ID'] == req.survey_id]
        if survey_quotas.empty:
            return {"email": "Survey not found."}
        
        opp_name = survey_quotas.iloc[0]['Opp_Name']
        stalled_keys = {(s['Survey_ID'], s['Quota_Name']) for s in get_all_stalls(quotas_df)}
        lagging_keys = {(l['Survey_ID'], l['Quota_Name']) for l in get_all_lags(quotas_df)}
        
        # Find overall quota
        overall_row = survey_quotas[survey_quotas['Quota_Name'].str.contains('Overall', case=False, na=False)]
        if not overall_row.empty:
            overall_filled = int(overall_row.iloc[0]['Current_Count'])
            overall_target = int(overall_row.iloc[0]['Target_Count'])
            overall_remaining = overall_target - overall_filled
        else:
            overall_filled = int(survey_quotas['Current_Count'].sum())
            overall_target = int(survey_quotas['Target_Count'].sum())
            overall_remaining = overall_target - overall_filled
        
        if req.template_type == "custom" and req.selected_quotas:
            # Custom template: focus on selected quotas
            selected = survey_quotas[survey_quotas['Quota_Name'].isin(req.selected_quotas)]
            quota_lines = "\n".join([
                f"- {row['Quota_Name']} — {int(row['Current_Count'])} / {int(row['Target_Count'])}"
                for _, row in selected.iterrows()
            ])
            
            email = f"""Hi team,

We'd like to ask you to focus your sampling efforts on the following quotas for {opp_name}:

{quota_lines}

Please prioritize these in your next delivery. Let us know if you have any questions.

Thanks,"""
        
        else:
            # Base template: overall + all open quotas + lagging callout
            open_quotas = survey_quotas[survey_quotas['Responses_Remaining'].astype(int) > 0]
            quota_lines = "\n".join([
                f"- {row['Quota_Name']} — {int(row['Current_Count'])} / {int(row['Target_Count'])}"
                for _, row in open_quotas.iterrows()
            ])
            
            # Find lagging quotas for this survey
            lagging_for_survey = [
                row for _, row in open_quotas.iterrows()
                if (str(row['Survey_ID']), str(row['Quota_Name'])) in lagging_keys
            ]
            
            lagging_section = ""
            if lagging_for_survey:
                lagging_lines = "\n".join([
                    f"- {row['Quota_Name']} — {int(row['Current_Count'])} / {int(row['Target_Count'])}"
                    for row in lagging_for_survey
                ])
                lagging_section = f"""
The following quotas are lagging behind and could use extra attention:

{lagging_lines}

Please focus your efforts on filling these quotas as a priority."""
            
            email = f"""Hi team,

The survey is currently at {overall_filled}, and we need {overall_remaining} more to close fielding. Here are the current open quotas:

{quota_lines}
{lagging_section}

Thanks,"""
        
        return {"email": email.strip()}
        
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


class ClientUpdateRequest(BaseModel):
    survey_id: str
    template_type: str  # "brief" or "detailed"
    since_date: str  # "YYYY-MM-DD"
    client_name: str = ""
    sender_name: str = ""


@app.post("/api/client-update")
def generate_client_update(req: ClientUpdateRequest):
    """Generates a client update email from templates + live data."""
    try:
        # Get current quota data
        config_df = load_survey_config(DEFAULT_CONFIG_FILE)
        quotas_df = fetch_all_quotas(config_df)
        
        if quotas_df.empty:
            return {"email": "No data available."}
        
        survey_quotas = quotas_df[quotas_df['Survey_ID'] == req.survey_id]
        if survey_quotas.empty:
            return {"email": "Survey not found."}
        
        opp_name = survey_quotas.iloc[0]['Opp_Name']
        hidden_keys = get_hidden_quotas()
        
        # Get overall quota to determine percentage
        overall_row = survey_quotas[survey_quotas['Quota_Name'].str.contains('Overall', case=False, na=False)]
        if not overall_row.empty:
            overall_filled = int(overall_row.iloc[0]['Current_Count'])
            overall_target = int(overall_row.iloc[0]['Target_Count'])
        else:
            overall_filled = int(survey_quotas['Current_Count'].sum())
            overall_target = int(survey_quotas['Target_Count'].sum())
        overall_pct = round(overall_filled / overall_target * 100) if overall_target > 0 else 0
        
        # Determine Smart Template Routing
        resolved_template_type = req.template_type
        if resolved_template_type == "smart":
            if overall_pct < 20:
                resolved_template_type = "launch"
            elif overall_pct > 80:
                resolved_template_type = "closing"
            else:
                resolved_template_type = "brief"  # default mid-fielding
                
        # Load templates
        with open('client_update_templates.json', 'r') as f:
            templates = json.load(f)
        
        variations = templates.get(resolved_template_type, [])
        if not variations:
            # Fallback
            variations = templates.get("brief", [])
            if not variations:
                return {"email": "Invalid template type."}
        
        template = random.choice(variations)
        
        # Get historical data for computing deltas
        hist_counts = get_quota_counts_at_date(req.survey_id, req.since_date)
        
        # Compute completes gained
        overall_old = 0
        if hist_counts:
            for qname, data in hist_counts.items():
                if 'overall' in qname.lower():
                    overall_old = data['count']
                    break
        completes_gained = overall_filled - overall_old
        
        # Build quota lists
        open_quotas = survey_quotas[survey_quotas['Responses_Remaining'].astype(int) > 0]
        # Filter out hidden quotas from display
        open_quotas_visible = open_quotas[
            ~open_quotas.apply(lambda r: (str(r['Survey_ID']), str(r['Quota_Name'])) in hidden_keys, axis=1)
        ]
        
        # Brief: simple list
        open_lines = []
        for _, row in open_quotas_visible.iterrows():
            q_name = str(row['Quota_Name'])
            open_lines.append(f"- {q_name} — {int(row['Current_Count'])} / {int(row['Target_Count'])}")
        open_quotas_list = "\n".join(open_lines) if open_lines else "All quotas are filled!"
        
        # Detailed: list with deltas
        detailed_lines = []
        for _, row in open_quotas_visible.iterrows():
            q_name = str(row['Quota_Name'])
            current = int(row['Current_Count'])
            target = int(row['Target_Count'])
            old_count = hist_counts.get(q_name, {}).get('count', current)
            delta = current - old_count
            delta_str = f"+{delta}" if delta > 0 else str(delta)
            detailed_lines.append(f"- {q_name} — {current} / {target} ({delta_str} since last update)")
        detailed_quotas_list = "\n".join(detailed_lines) if detailed_lines else "All quotas are filled!"
        
        # Closed quotas section
        closed_section = ""
        closed_quotas = survey_quotas[
            (survey_quotas['Responses_Remaining'].astype(int) <= 0)
        ]
        # Find which ones were open at the since_date
        newly_closed = []
        for _, row in closed_quotas.iterrows():
            q_name = str(row['Quota_Name'])
            if q_name in hist_counts:
                old_remaining = hist_counts[q_name]['target'] - hist_counts[q_name]['count']
                if old_remaining > 0:
                    newly_closed.append(q_name)
        
        if newly_closed:
            closed_lines = "\n".join([f"- ✅ {q}" for q in newly_closed])
            closed_section = f"Quotas Closed Since Last Update:\n{closed_lines}"
        
        # ETA section
        eta_lines = []
        for _, row in open_quotas_visible.iterrows():
            q_name = str(row['Quota_Name'])
            vel_data = calculate_velocity(
                str(row['Survey_ID']), q_name,
                int(row['Current_Count']), int(row['Target_Count'])
            )
            est_days = vel_data.get('estimated_days_remaining')
            if est_days is not None:
                eta_lines.append(f"- {q_name}: ~{est_days} days remaining")
        
        eta_section = ""
        if eta_lines:
            eta_section = "Estimated Time to Close:\n" + "\n".join(eta_lines)
        
        # Lagging section
        all_lags = get_all_lags(quotas_df)
        lagging_for_survey = [
            l for l in all_lags
            if l.get('Survey_ID') == req.survey_id
            and (l.get('Survey_ID'), l.get('Quota_Name')) not in hidden_keys
        ]
        lagging_section = ""
        if lagging_for_survey:
            lag_lines = "\n".join([
                f"- ⚠️ {l.get('Quota_Name')}: {l.get('Current_Count')}/{l.get('Target_Count')}"
                for l in lagging_for_survey
            ])
            lagging_section = f"Quotas Falling Behind:\n{lag_lines}"
        
        # Format dates nicely
        from datetime import datetime
        try:
            date_from = datetime.strptime(req.since_date, '%Y-%m-%d').strftime('%m/%d')
        except:
            date_from = req.since_date
        date_to = datetime.now().strftime('%m/%d')
        
        # Fill template
        client_name = req.client_name if req.client_name else "team"
        sender_name = req.sender_name if req.sender_name else "[Your Name]"
        
        email_parts = [
            template['greeting'].replace('{client_name}', client_name),
            "",
            template['body']
                .replace('{project_name}', opp_name)
                .replace('{overall_filled}', str(overall_filled))
                .replace('{overall_target}', str(overall_target))
                .replace('{overall_pct}', str(overall_pct))
                .replace('{open_quotas_list}', open_quotas_list)
                .replace('{detailed_quotas_list}', detailed_quotas_list)
                .replace('{completes_gained}', str(completes_gained))
                .replace('{date_from}', date_from)
                .replace('{date_to}', date_to)
                .replace('{closed_quotas_section}', closed_section)
                .replace('{eta_section}', eta_section)
                .replace('{lagging_section}', lagging_section),
            "",
            template['sign_off'].replace('{sender_name}', sender_name)
        ]
        
        # Clean up empty sections (double newlines from empty sections)
        email = "\n".join(email_parts)
        while "\n\n\n" in email:
            email = email.replace("\n\n\n", "\n\n")
        
        return {"email": email.strip()}
        
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
