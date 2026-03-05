import pandas as pd

def load_survey_config(file_path='survey_config.csv'):
    """
    Reads a local configuration CSV file and returns active survey configurations.
    
    The file must contain the following columns:
    'Opp_Name', 'Qualtrics_API_Token', 'Data_Center_ID', 'Survey_ID', 'Is_Active'
    
    Args:
        file_path (str): Path to the configuration file.
        
    Returns:
        pd.DataFrame: Filtered DataFrame containing only active surveys.
        
    Raises:
        FileNotFoundError: If the file is not found at the specified path.
        ValueError: If any of the required columns are missing from the CSV.
    """
    required_columns = [
        'Opp_Name', 
        'Qualtrics_API_Token', 
        'Data_Center_ID', 
        'Survey_ID', 
        'Is_Active'
    ]
    
    try:
        # Load the CSV file
        df = pd.read_csv(file_path)
        
        # Check if all required columns exist
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            raise ValueError(f"Missing required columns in {file_path}: {', '.join(missing_columns)}")
        
        # Filter the DataFrame for rows where 'Is_Active' is True
        # Using boolean comparison to ensure correctness
        active_df = df[df['Is_Active'] == True].copy()
        
        return active_df
        
    except FileNotFoundError:
        # Re-raise with a clear message or handle as needed
        raise FileNotFoundError(f"Configuration file not found: {file_path}")
    except Exception as e:
        # Catch other potential errors (like missing columns) and re-raise
        raise e

if __name__ == "__main__":
    # Example usage:
    # try:
    #     config = load_survey_config('survey_config.csv')
    #     print(config)
    # except Exception as e:
    #     print(f"Error: {e}")
    pass
