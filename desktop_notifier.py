import subprocess
import html

def send_mac_notification(title, message, subtitle=""):
    """
    Sends a native macOS desktop notification using AppleScript (osascript).
    """
    # Escape quotes to prevent injection into AppleScript
    safe_title = title.replace('"', '\\"')
    safe_message = message.replace('"', '\\"')
    safe_subtitle = subtitle.replace('"', '\\"')
    
    script = f'display notification "{safe_message}" with title "{safe_title}"'
    if subtitle:
        script += f' subtitle "{safe_subtitle}"'
        
    try:
        subprocess.run(['osascript', '-e', script], check=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"Failed to send native notification: {e}")
        return False

def extract_titles_for_notification(alerts_text):
    """
    Helper function to parse LLM string or raw text to get a short title for MacOS notifications.
    Since OS notifications shouldn't contain massive paragraphs of text.
    """
    # Just grab the first ~100 chars or summary for the notification body, 
    # since Mac notifications don't format markdown well.
    clean_text = alerts_text.replace('*', '').replace('#', '').strip()
    
    if len(clean_text) > 200:
        return clean_text[:197] + "..."
    return clean_text
