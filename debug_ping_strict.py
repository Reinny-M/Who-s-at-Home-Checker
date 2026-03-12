import subprocess
import platform
import sys

def ping_check(ip: str) -> bool:
    print(f"\n--- Testing IP: '{ip}' ---")
    
    param = '-n' if platform.system().lower() == 'windows' else '-c'
    timeout_flag = '-w' if platform.system().lower() == 'linux' else '-W'
    
    # Mac ping -W is in milliseconds, Linux -w is in seconds
    timeout_val = '1000' if platform.system().lower() == 'darwin' else '1'
    
    command = ['ping', param, '1', timeout_flag, timeout_val, ip]
    print(f"Command list: {command}")
    print(f"Command str: {' '.join(command)}")
    
    try:
        # We use check_call which raises on non-zero exit code
        subprocess.check_call(command)
        print("Result: SUCCESS (Return Code 0)")
        return True
    except subprocess.CalledProcessError as e:
        print(f"Result: FAILED (Return Code {e.returncode})")
        return False
    except Exception as e:
        print(f"Result: ERROR ({e})")
        return False

if __name__ == "__main__":
    # Test the problematic inputs reported by user
    ping_check("23123") 
    ping_check("213123")
    ping_check("192.168.1.1") # Router (likely online)
    ping_check("127.0.0.1")   # Localhost
