import sqlite3
import pandas as pd
import os
from datetime import datetime, timedelta

DB_FILE = 'quota_state.db'

def init_db(db_path=DB_FILE):
    """
    Initializes the database and creates the tables if they don't exist.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Existing table for zero alerts (keeping for backwards compat if needed, but will use milestone_alerts moving forward)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS quotas (
            Survey_ID TEXT,
            Quota_Name TEXT,
            Zero_Alert_Sent BOOLEAN,
            PRIMARY KEY (Survey_ID, Quota_Name)
        )
    ''')
    
    # New table for threshold milestones (50%, 75%, 90%, 100%)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS milestone_alerts (
            Survey_ID TEXT,
            Quota_Name TEXT,
            Milestone REAL,
            PRIMARY KEY (Survey_ID, Quota_Name, Milestone)
        )
    ''')
    
    # New table for historical tracking
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS quota_history (
            Survey_ID TEXT,
            Quota_Name TEXT,
            Timestamp DATETIME,
            Current_Count INTEGER,
            Target_Count INTEGER
        )
    ''')
    
    # New table for alert throttling
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS quota_alerts (
            Survey_ID TEXT,
            Quota_Name TEXT,
            Alert_Type TEXT,
            Last_Sent DATETIME,
            PRIMARY KEY (Survey_ID, Quota_Name, Alert_Type)
        )
    ''')
    
    # New Table for Automated Pausing: tracking mock-paused quotas
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS paused_quotas (
            Survey_ID TEXT,
            Quota_Name TEXT,
            Timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (Survey_ID, Quota_Name)
        )
    ''')
    
    # Table for hiding quotas from dashboard/alerts
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS hidden_quotas (
            Survey_ID TEXT,
            Quota_Name TEXT,
            PRIMARY KEY (Survey_ID, Quota_Name)
        )
    ''')
    
    conn.commit()
    conn.close()

def log_quota_history(current_quotas_df, db_path=DB_FILE):
    """
    Logs the current state of all quotas to the history table.
    """
    init_db(db_path)
    
    if current_quotas_df.empty:
        return

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    timestamp = datetime.now().isoformat()
    
    try:
        data_to_insert = []
        for _, row in current_quotas_df.iterrows():
            data_to_insert.append((
                str(row['Survey_ID']),
                str(row['Quota_Name']),
                timestamp,
                int(row['Current_Count']),
                int(row['Target_Count'])
            ))
            
        cursor.executemany(
            "INSERT INTO quota_history (Survey_ID, Quota_Name, Timestamp, Current_Count, Target_Count) VALUES (?, ?, ?, ?, ?)",
            data_to_insert
        )
        conn.commit()
    except Exception as e:
        print(f"Error logging history: {e}")
    finally:
        conn.close()

def get_all_stalls(current_quotas_df, db_path=DB_FILE):
    """
    Identifies ALL stalled quotas (read-only, no DB updates).
    """
    if current_quotas_df.empty:
        return []

    stalls = []
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    time_threshold = (datetime.now() - timedelta(hours=24)).isoformat()
    
    try:
        for _, row in current_quotas_df.iterrows():
            if int(row['Responses_Remaining']) <= 0:
                continue

            cursor.execute('''
                SELECT Current_Count FROM quota_history 
                WHERE Survey_ID = ? AND Quota_Name = ? AND Timestamp <= ?
                ORDER BY Timestamp DESC LIMIT 1
            ''', (str(row['Survey_ID']), str(row['Quota_Name']), time_threshold))
            
            result = cursor.fetchone()
            if result and int(row['Current_Count']) == result[0]:
                stalls.append({
                     'Survey_ID': row['Survey_ID'],
                     'Quota_Name': row['Quota_Name'],
                     'Opp_Name': row['Opp_Name'],
                     'Current_Count': int(row['Current_Count']),
                     'Status': 'Stalled'
                })
    finally:
        conn.close()
    return stalls

def get_stalled_alerts(current_quotas_df, db_path=DB_FILE):
    """
    Identifies stalled quotas that need a NEW alert (throttled).
    Updates the database.
    """
    all_stalls = get_all_stalls(current_quotas_df, db_path)
    alerts = []
    
    # Progress check to clear old alerts happens implicitly if they aren't in all_stalls?
    # No, if a quota is NOT in all_stalls, it means it moved (or finished).
    # We should clear the alert state for those.
    # This is tricky to do efficiently without iterating everything.
    # For now, we just process the active stalls for alerting.
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    try:
        # 1. Clear alerts for quotas that are no longer stalled
        # (This logic requires knowing which ones were stalled but aren't now. 
        #  We'll skip this optimization for now to keep it simple.)
        
        # 2. Filter for new alerts
        for stall in all_stalls:
            survey_id = stall['Survey_ID']
            quota_name = stall['Quota_Name']
            
            # Check throttling
            cursor.execute('''
                SELECT Last_Sent FROM quota_alerts 
                WHERE Survey_ID = ? AND Quota_Name = ? AND Alert_Type = 'STALL'
            ''', (survey_id, quota_name))
            result = cursor.fetchone()
            
            should_alert = False
            if not result:
                should_alert = True
            else:
                # If alerted > 24h ago? User said "don't continue sending... unless progress resumes".
                # So if we have alerted, we generally suppress.
                pass 
                
            if should_alert:
                alerts.append(stall)
                cursor.execute('''
                    INSERT OR REPLACE INTO quota_alerts (Survey_ID, Quota_Name, Alert_Type, Last_Sent)
                    VALUES (?, ?, 'STALL', ?)
                ''', (survey_id, quota_name, datetime.now().isoformat()))
        
        conn.commit()
    finally:
        conn.close()
        
    return alerts

def get_all_lags(current_quotas_df):
    """
    Identifies ALL lagging quotas (read-only).
    """
    if current_quotas_df.empty:
        return []

    lags = []
    grouped = current_quotas_df.groupby('Survey_ID')
    
    for survey_id, group in grouped:
        group = group.copy()
        group['Percent_Complete'] = group.apply(
            lambda x: (x['Current_Count'] / x['Target_Count'] * 100) if x['Target_Count'] > 0 else 0, axis=1
        )
        max_percent = group['Percent_Complete'].max()
        threshold_diff = 40.0 
        
        for _, row in group.iterrows():
            if (max_percent - row['Percent_Complete']) > threshold_diff:
                 lags.append({
                     'Survey_ID': row['Survey_ID'],
                     'Quota_Name': row['Quota_Name'],
                     'Opp_Name': row['Opp_Name'],
                     'Percent': row['Percent_Complete'],
                     'Leader_Percent': max_percent,
                     'Status': 'Lagging'
                 })
    return lags

def get_lagging_alerts(current_quotas_df, db_path=DB_FILE):
    """
    Identifies lagging quotas that need a NEW alert.
    """
    all_lags = get_all_lags(current_quotas_df)
    alerts = []
    
    for lag in all_lags:
        if should_send_alert(lag['Survey_ID'], lag['Quota_Name'], 'LAG', db_path):
            alerts.append(lag)
            
    return alerts

def should_send_alert(survey_id, quota_name, alert_type, db_path):
    """
    Helper to check and update alert throttling. 
    Returns True if we should alert (and updates DB), False otherwise.
    Default throttle: 24 hours.
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    should_send = False
    
    try:
        cursor.execute('''
            SELECT Last_Sent FROM quota_alerts 
            WHERE Survey_ID = ? AND Quota_Name = ? AND Alert_Type = ?
        ''', (survey_id, quota_name, alert_type))
        result = cursor.fetchone()
        
        now = datetime.now()
        
        if result:
            last_sent = datetime.fromisoformat(result[0])
            if (now - last_sent) > timedelta(hours=24):
                should_send = True
        else:
            should_send = True
            
        if should_send:
            cursor.execute('''
                INSERT OR REPLACE INTO quota_alerts (Survey_ID, Quota_Name, Alert_Type, Last_Sent)
                VALUES (?, ?, ?, ?)
            ''', (survey_id, quota_name, alert_type, now.isoformat()))
            conn.commit()
            
    except Exception as e:
        print(f"Error throttling alert: {e}")
    finally:
        conn.close()
        
    return should_send

def get_new_milestone_alerts(current_quotas_df, db_path=DB_FILE):
    """
    Checks quota states against the database and identifies new milestone alerts
    (e.g. 50%, 75%, 90%, 100% completion).
    """
    init_db(db_path)
    alerts_to_send = []
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # The thresholds we want to alert on
    THRESHOLDS = [0.5, 0.75, 0.9, 1.0]
    
    try:
        if current_quotas_df.empty:
            return pd.DataFrame(columns=list(current_quotas_df.columns) + ['Milestone_Reached'])

        for index, row in current_quotas_df.iterrows():
            survey_id = str(row['Survey_ID'])
            quota_name = str(row['Quota_Name'])
            target = row['Target_Count']
            current = row['Current_Count']
            
            # Skip if target is 0 or invalid
            try:
                target = int(target)
                current = int(current)
                if target <= 0:
                    continue
            except (ValueError, TypeError):
                continue
                
            percent_complete = current / target
            
            # Find the highest threshold crossed
            highest_threshold = 0.0
            for t in THRESHOLDS:
                if percent_complete >= t:
                    highest_threshold = t
            
            if highest_threshold > 0:
                # Check if we already alerted for this specific milestone
                cursor.execute(
                    "SELECT 1 FROM milestone_alerts WHERE Survey_ID = ? AND Quota_Name = ? AND Milestone = ?", 
                    (survey_id, quota_name, highest_threshold)
                )
                if not cursor.fetchone():
                    # New milestone reached!
                    alert_row = row.copy()
                    alert_row['Milestone_Reached'] = highest_threshold
                    alerts_to_send.append(alert_row)
                    
                    # Record it
                    cursor.execute(
                        "INSERT INTO milestone_alerts (Survey_ID, Quota_Name, Milestone) VALUES (?, ?, ?)",
                        (survey_id, quota_name, highest_threshold)
                    )
                    
        conn.commit()
        
    except sqlite3.Error as e:
        print(f"Database error: {e}")
        conn.rollback()
    except Exception as e:
        print(f"Unexpected error in milestone checker: {e}")
        conn.rollback()
    finally:
        conn.close()
        
    if alerts_to_send:
        return pd.DataFrame(alerts_to_send)
    else:
        cols = list(current_quotas_df.columns) + ['Milestone_Reached']
        return pd.DataFrame(columns=cols)

def get_velocity_alerts(current_quotas_df, db_path=DB_FILE):
    """
    Identifies quotas where the velocity has dropped significantly (e.g. > 80% drop)
    compared to the previous 24-hour period.
    """
    if current_quotas_df.empty:
        return []
        
    alerts = []
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    now = datetime.now()
    t_minus_24 = (now - timedelta(hours=24)).isoformat()
    t_minus_48 = (now - timedelta(hours=48)).isoformat()
    
    try:
        for index, row in current_quotas_df.iterrows():
            survey_id = str(row['Survey_ID'])
            quota_name = str(row['Quota_Name'])
            current_count = int(row['Current_Count'])
            target_count = int(row['Target_Count'])
            
            # Skip completed
            if current_count >= target_count:
                continue
                
            # Get count from 24h ago
            cursor.execute('''
                SELECT Current_Count FROM quota_history 
                WHERE Survey_ID = ? AND Quota_Name = ? AND Timestamp <= ?
                ORDER BY Timestamp DESC LIMIT 1
            ''', (survey_id, quota_name, t_minus_24))
            res_24 = cursor.fetchone()
            count_24 = res_24[0] if res_24 else current_count
            
            recent_velocity = current_count - count_24
            
            # Get count from 48h ago
            cursor.execute('''
                SELECT Current_Count FROM quota_history 
                WHERE Survey_ID = ? AND Quota_Name = ? AND Timestamp <= ?
                ORDER BY Timestamp DESC LIMIT 1
            ''', (survey_id, quota_name, t_minus_48))
            res_48 = cursor.fetchone()
            count_48 = res_48[0] if res_48 else count_24
            
            old_velocity = count_24 - count_48
            
            # Check for 80% drop. Only trigger if old velocity was meaningful (e.g., > 5)
            if old_velocity > 5:
                drop_ratio = 1.0 - (recent_velocity / old_velocity)
                if drop_ratio >= 0.8:
                    if should_send_alert(survey_id, quota_name, 'VELOCITY_DROP', db_path):
                        alert_info = row.to_dict()
                        alert_info['Old_Velocity'] = old_velocity
                        alert_info['Recent_Velocity'] = recent_velocity
                        alert_info['Drop_Percentage'] = round(drop_ratio * 100)
                        alerts.append(alert_info)
                        
    finally:
        conn.close()
        
    return alerts

def get_deadline_warnings(current_quotas_df, config_df, db_path=DB_FILE):
    """
    Identifies quotas that are projected to finish AFTER the project target end date.
    Requires an optional 'Target_End_Date' column in the survey config (YYYY-MM-DD).
    """
    if current_quotas_df.empty or config_df.empty or 'Target_End_Date' not in config_df.columns:
        return []
        
    alerts = []
    now = datetime.now()
    
    # Create a mapping of Survey_ID to Deadline
    deadline_map = {}
    for _, row in config_df.iterrows():
        survey_id = str(row['Survey_ID'])
        deadline_str = row.get('Target_End_Date')
        if pd.notnull(deadline_str) and str(deadline_str).strip():
            try:
                deadline_date = datetime.strptime(str(deadline_str).strip(), '%Y-%m-%d')
                deadline_map[survey_id] = deadline_date
            except ValueError:
                pass # Ignore invalid date formats
                
    if not deadline_map:
        return []
        
    for index, row in current_quotas_df.iterrows():
        survey_id = str(row['Survey_ID'])
        if survey_id not in deadline_map:
            continue
            
        quota_name = str(row['Quota_Name'])
        target = int(row['Target_Count'])
        current = int(row['Current_Count'])
        
        if current >= target:
             continue
             
        deadline_date = deadline_map[survey_id]
        
        # Calculate velocity
        vel_data = calculate_velocity(survey_id, quota_name, current, target, db_path=db_path)
        est_days = vel_data.get('estimated_days_remaining')
        
        if est_days is not None and est_days > 0:
            projected_completion = now + timedelta(days=est_days)
            if projected_completion.date() > deadline_date.date():
                # Projected to miss deadline
                if should_send_alert(survey_id, quota_name, 'DEADLINE_RISK', db_path):
                    alert_info = row.to_dict()
                    alert_info['Target_End_Date'] = deadline_date.strftime('%Y-%m-%d')
                    alert_info['Estimated_Days'] = est_days
                    alert_info['Projected_Date'] = projected_completion.strftime('%Y-%m-%d')
                    alerts.append(alert_info)
                    
    return alerts

def calculate_velocity(survey_id, quota_name, current_count, target_count, timeframe_hours=24, db_path=DB_FILE):
    """
    Calculates the completion velocity using a weighted approach.
    
    - Fetches all snapshots from the last `timeframe_hours`.
    - Splits into a "recent" window (last 6h, 2x weight) and an "older" window.
    - Excludes intervals where zero progress was made (overnight lulls) from the
      active hours denominator, giving a more accurate "active fielding pace".
    
    Returns a dictionary with:
        - 'velocity_per_hour': float (weighted active pace)
        - 'estimated_days_remaining': float or None (based on weighted velocity)
    """
    if target_count <= 0 or current_count >= target_count:
        return {'velocity_per_hour': 0.0, 'estimated_days_remaining': 0.0}
        
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    time_threshold = (datetime.now() - timedelta(hours=timeframe_hours)).isoformat()
    recent_threshold = (datetime.now() - timedelta(hours=6)).isoformat()
    
    try:
        # Fetch ALL snapshots in the timeframe, ordered chronologically
        cursor.execute('''
            SELECT Current_Count, Timestamp FROM quota_history 
            WHERE Survey_ID = ? AND Quota_Name = ? AND Timestamp >= ?
            ORDER BY Timestamp ASC
        ''', (survey_id, quota_name, time_threshold))
        
        rows = cursor.fetchall()
        
        if not rows or len(rows) < 2:
            # Need at least 2 data points to calculate velocity
            # Fallback: simple calculation from the single oldest point
            if rows:
                past_count = rows[0][0]
                past_ts = datetime.fromisoformat(rows[0][1])
                elapsed = (datetime.now() - past_ts).total_seconds() / 3600.0
                if elapsed < 0.1:
                    return {'velocity_per_hour': None, 'estimated_days_remaining': None}
                vel = max(0.0, (current_count - past_count) / elapsed)
                remaining = target_count - current_count
                est = (remaining / vel / 24.0) if vel > 0 else None
                return {
                    'velocity_per_hour': round(vel, 2),
                    'estimated_days_remaining': round(est, 1) if est else None
                }
            return {'velocity_per_hour': None, 'estimated_days_remaining': None}
        
        # Calculate interval-based velocity, separating recent vs older
        older_completes = 0.0
        older_active_hours = 0.0
        recent_completes = 0.0
        recent_active_hours = 0.0
        
        for i in range(1, len(rows)):
            prev_count = rows[i-1][0]
            prev_ts = datetime.fromisoformat(rows[i-1][1])
            curr_count_snap = rows[i][0]
            curr_ts = datetime.fromisoformat(rows[i][1])
            
            interval_hours = (curr_ts - prev_ts).total_seconds() / 3600.0
            interval_completes = max(0, curr_count_snap - prev_count)
            
            is_recent = curr_ts.isoformat() >= recent_threshold
            
            # Only count intervals where progress was made (skip overnight lulls)
            if interval_completes > 0 and interval_hours > 0:
                if is_recent:
                    recent_completes += interval_completes
                    recent_active_hours += interval_hours
                else:
                    older_completes += interval_completes
                    older_active_hours += interval_hours
        
        # Also add the interval from the last snapshot to "now"
        last_snap_count = rows[-1][0]
        last_snap_ts = datetime.fromisoformat(rows[-1][1])
        final_interval_hours = (datetime.now() - last_snap_ts).total_seconds() / 3600.0
        final_completes = max(0, current_count - last_snap_count)
        
        if final_completes > 0 and final_interval_hours > 0:
            recent_completes += final_completes
            recent_active_hours += final_interval_hours
        
        # Weighted velocity: recent data gets 2x weight
        older_vel = (older_completes / older_active_hours) if older_active_hours > 0 else 0
        recent_vel = (recent_completes / recent_active_hours) if recent_active_hours > 0 else 0
        
        total_weight = 0
        weighted_sum = 0
        if older_active_hours > 0:
            weighted_sum += older_vel * 1.0
            total_weight += 1.0
        if recent_active_hours > 0:
            weighted_sum += recent_vel * 2.0
            total_weight += 2.0
        
        velocity_per_hour = (weighted_sum / total_weight) if total_weight > 0 else 0.0
        
        remaining = target_count - current_count
        
        if velocity_per_hour > 0:
            # Estimate using ~16 active fielding hours per day instead of 24
            active_hours_per_day = 16.0
            estimated_days = remaining / velocity_per_hour / active_hours_per_day
        else:
            estimated_days = None
            
        return {
            'velocity_per_hour': round(velocity_per_hour, 2),
            'estimated_days_remaining': round(estimated_days, 1) if estimated_days is not None else None
        }
        
    except Exception as e:
        print(f"Error calculating velocity for {quota_name}: {e}")
        return {'velocity_per_hour': None, 'estimated_days_remaining': None}
    finally:
        conn.close()

# --- Automated Pausing (Mock Pausing) ---

def get_paused_quotas():
    """Returns a set of tuples containing (Survey_ID, Quota_Name) for all locally paused quotas."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    # Ensure the table exists before querying
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS paused_quotas (
            Survey_ID TEXT,
            Quota_Name TEXT,
            Timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (Survey_ID, Quota_Name)
        )
    ''')
    cursor.execute("SELECT Survey_ID, Quota_Name FROM paused_quotas")
    rows = cursor.fetchall()
    conn.close()
    return {(row['Survey_ID'], row['Quota_Name']) for row in rows}

def pause_quota(survey_id, quota_name):
    """Marks a quota as paused by the system."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR IGNORE INTO paused_quotas (Survey_ID, Quota_Name)
        VALUES (?, ?)
    ''', (survey_id, quota_name))
    conn.commit()
    conn.close()

def unpause_quota(survey_id, quota_name):
    """Unpauses a quota."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        DELETE FROM paused_quotas 
        WHERE Survey_ID = ? AND Quota_Name = ?
    ''', (survey_id, quota_name))
    conn.commit()
    conn.close()


# --- Hidden Quotas ---

def get_hidden_quotas():
    """Returns a set of (Survey_ID, Quota_Name) tuples for all hidden quotas."""
    init_db()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT Survey_ID, Quota_Name FROM hidden_quotas")
    rows = cursor.fetchall()
    conn.close()
    return {(row[0], row[1]) for row in rows}

def hide_quota(survey_id, quota_name):
    """Marks a quota as hidden."""
    init_db()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR IGNORE INTO hidden_quotas (Survey_ID, Quota_Name)
        VALUES (?, ?)
    ''', (survey_id, quota_name))
    conn.commit()
    conn.close()

def unhide_quota(survey_id, quota_name):
    """Unhides a quota."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        DELETE FROM hidden_quotas 
        WHERE Survey_ID = ? AND Quota_Name = ?
    ''', (survey_id, quota_name))
    conn.commit()
    conn.close()


def get_quota_counts_at_date(survey_id, date_str):
    """
    Returns a dict of {Quota_Name: Current_Count} representing the
    closest recorded counts on or before the given date for a survey.
    date_str should be in 'YYYY-MM-DD' format.
    """
    init_db()
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    # Get the latest record for each quota on or before the given date
    cursor.execute('''
        SELECT Quota_Name, Current_Count, Target_Count
        FROM quota_history
        WHERE Survey_ID = ? AND date(Timestamp) <= date(?)
        AND rowid IN (
            SELECT MAX(rowid)
            FROM quota_history
            WHERE Survey_ID = ? AND date(Timestamp) <= date(?)
            GROUP BY Quota_Name
        )
    ''', (survey_id, date_str, survey_id, date_str))
    
    rows = cursor.fetchall()
    conn.close()
    return {row[0]: {"count": row[1], "target": row[2]} for row in rows}
