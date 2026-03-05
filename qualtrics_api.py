import requests
import pandas as pd

def fetch_all_quotas(config_df):
    """
    Fetches quota information for each survey in the provided configuration DataFrame.

    Args:
        config_df (pd.DataFrame): A DataFrame containing survey configuration with columns:
                                  'Opp_Name', 'Qualtrics_API_Token', 'Data_Center_ID', 'Survey_ID'.

    Returns:
        pd.DataFrame: A flattened DataFrame containing quota details:
                      'Opp_Name', 'Survey_ID', 'Quota_Name', 'Target_Count', 
                      'Current_Count', 'Responses_Remaining'.
    """
    
    all_quotas = []

    if config_df.empty:
        print("Warning: Configuration DataFrame is empty.")
        return pd.DataFrame(columns=[
            'Opp_Name', 'Survey_ID', 'Quota_Name', 
            'Target_Count', 'Current_Count', 'Responses_Remaining'
        ])

    for index, row in config_df.iterrows():
        # Using .get with defaults to avoid KeyErrors if columns are missing (though previous step checks this)
        opp_name = row.get('Opp_Name')
        api_token = row.get('Qualtrics_API_Token')
        data_center_id = row.get('Data_Center_ID')
        survey_id = row.get('Survey_ID')

        if not all([api_token, data_center_id, survey_id]):
            print(f"Skipping row {index}: Missing required configuration fields.")
            continue

        url = f"https://{data_center_id}.qualtrics.com/API/v3/surveys/{survey_id}/quotas"
        headers = {
            "X-API-TOKEN": str(api_token)
        }

        try:
            response = requests.get(url, headers=headers)
            response.raise_for_status()
            
            data = response.json()
            
            # Navigate to result.elements
            if 'result' in data and 'elements' in data['result']:
                quotas = data['result']['elements']
                
                for quota in quotas:
                    # Extract fields
                    quota_name = quota.get('name', 'Unknown Quota')
                    # API returns 'quota' for the target limit and 'count' for current responses
                    target_count = quota.get('quota') 
                    current_count = quota.get('count', 0)
                    
                    # Handle cases where limit might be None (e.g., unlimited)
                    if target_count is None:
                        target_count = 0
                    
                    try:
                        target_count = int(target_count)
                        current_count = int(current_count)
                    except (ValueError, TypeError):
                        print(f"Warning: Non-numeric quota values for '{quota_name}' in survey {survey_id}. Skipping.")
                        continue

                    responses_remaining = target_count - current_count
                    
                    # Store the top-level (Overall) quota
                    all_quotas.append({
                        'Opp_Name': opp_name,
                        'Survey_ID': survey_id,
                        'Quota_Name': quota_name,
                        'Target_Count': target_count,
                        'Current_Count': current_count,
                        'Responses_Remaining': responses_remaining,
                        'Is_Sub_Quota': False,
                        'Parent_Quota': None
                    })
                    
                    
                    # Check for combinations (used in Cross-Logic quotas)
                    sub_quota_sources = []
                    if 'combinations' in quota:
                        sub_quota_sources = quota['combinations']
                    elif 'subQuotas' in quota:
                        sub_quota_sources = quota['subQuotas']
                        
                    for sub in sub_quota_sources:
                        # Extract name, default to description if name is absent
                        sub_name = sub.get('name')
                        if not sub_name:
                            sub_name = sub.get('description', 'Unknown Sub-Quota')
                            # Clean up Qualtrics logic strings (e.g. "And Which age group... Is Selected Or ...")
                            sub_name = sub_name.replace(' Is Selected', '').replace('And ', '').replace(' Or ', ' / ')
                            
                            # Clean each segment separated by ' / '
                            clean_parts = []
                            for part in sub_name.split(' / '):
                                if '?' in part:
                                    clean_parts.append(part.split('?')[-1].strip())
                                else:
                                    clean_parts.append(part.strip())
                            sub_name = ' / '.join(clean_parts)
                            
                        sub_target = sub.get('quota', 0)
                        sub_current = sub.get('count', 0)
                        
                        if sub_target is None:
                            sub_target = 0
                            
                        try:
                            sub_target = int(sub_target)
                            sub_current = int(sub_current)
                        except (ValueError, TypeError):
                            continue
                            
                        sub_remaining = sub_target - sub_current
                        
                        all_quotas.append({
                            'Opp_Name': opp_name,
                            'Survey_ID': survey_id,
                            'Quota_Name': f"{quota_name} - {sub_name}",
                            'Target_Count': sub_target,
                            'Current_Count': sub_current,
                            'Responses_Remaining': sub_remaining,
                            'Is_Sub_Quota': True,
                            'Parent_Quota': quota_name
                        })
            else:
                # Log if structure is unexpected, but don't crash
                print(f"Warning: Unexpected JSON structure for survey {survey_id}.")

        except requests.exceptions.RequestException as e:
            print(f"Error fetching quotas for survey {survey_id} ({opp_name}): {e}")
        except ValueError as e: # Catch JSON decoding errors
            print(f"Error parsing JSON for survey {survey_id} ({opp_name}): {e}")
        except Exception as e:
            print(f"An unexpected error occurred for survey {survey_id} ({opp_name}): {e}")

    # Create the resulting DataFrame
    results_df = pd.DataFrame(all_quotas)
    
    # Ensure columns are in the specific order requested
    expected_columns = [
        'Opp_Name', 'Survey_ID', 'Quota_Name', 
        'Target_Count', 'Current_Count', 'Responses_Remaining',
        'Is_Sub_Quota', 'Parent_Quota'
    ]
    
    # If results_df is empty, it won't have columns yet, so we enforce them
    if results_df.empty:
        results_df = pd.DataFrame(columns=expected_columns)
    else:
        # Reorder columns to match requirement
        # Add any missing columns with None just in case (though our logic ensures they exist)
        for col in expected_columns:
            if col not in results_df.columns:
                results_df[col] = None
        results_df = results_df[expected_columns]

    return results_df
