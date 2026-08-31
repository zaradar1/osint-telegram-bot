#!/usr/bin/env python3
import subprocess
import sys
import os

def main():
    # Get the directory where keep_alive.py is located
    dir_path = os.path.dirname(os.path.abspath(__file__))
    script_path = os.path.join(dir_path, "tg_osint_bot.py")
    
    # Check if script exists
    if not os.path.exists(script_path):
        print(f"Error: {script_path} not found.")
        sys.exit(1)
        
    try:
        # Run 'ps ux' to see running processes for the current user
        ps_output = subprocess.check_output(["ps", "ux"]).decode()
        
        # Check if the bot script is in the process list
        # We search specifically for the script name and ensure it's not our grep matching
        is_running = False
        for line in ps_output.splitlines():
            if "tg_osint_bot.py" in line and "python" in line:
                is_running = True
                break
                
        if not is_running:
            print("OSINT Bot is not running. Launching daemon process...")
            # Launch the script detached in the background
            # start_new_session=True detaches the child process group so it persists after parent exits
            subprocess.Popen(
                [sys.executable, script_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True
            )
            print("OSINT Bot launched successfully.")
        else:
            print("OSINT Bot is already active.")
            
    except Exception as e:
        print(f"Error running keep-alive check: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
