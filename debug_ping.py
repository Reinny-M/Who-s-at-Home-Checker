import subprocess
import platform
import sys

def ping_check(ip: str) -> bool:
    print(f"\n--- Testing IP: '{ip}' ---")
    param = '-n' if platform.system().lower() == 'windows' else '-c'
    # macOS use -W (ms), Linux use -w (s)
    if platform.system().lower() == 'darwin':
        timeout_flag = '-W'
        timeout_val = '1000' # 1000ms
    else:
        timeout_flag = '-w'
        timeout_val = '1' # 1s
    
    command = ['ping', param, '1', timeout_flag, timeout_val, ip]
    print(f"Command: {command}")
    
    try:
        # Run without suppressing output first to see what happens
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
    # Test cases
    ping_check("127.0.0.1") # Should pass
    ping_check("192.168.1.254") # Should (likely) fail/timeout
    ping_check("123123") # Invalid/Weird format
    ping_check("invalid_host_xyz") # DNS fail
