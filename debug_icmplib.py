from icmplib import ping
import sys

def test_ping(ip):
    print(f"\n--- Testing {ip} ---")
    try:
        # privileged=False (UDP mode)
        host = ping(ip, count=2, interval=0.5, timeout=1.0, privileged=False)
        print(f"  [Unprivileged] Alive: {host.is_alive}, RTT: {host.avg_rtt}, Jitter: {host.jitter}")
        
        # Also try privileged=True (might fail without sudo)
        try:
            host_priv = ping(ip, count=2, interval=0.5, timeout=1.0, privileged=True)
            print(f"  [Privileged]   Alive: {host_priv.is_alive}, RTT: {host_priv.avg_rtt}")
        except Exception as e:
            print(f"  [Privileged]   Failed: {e}")

    except Exception as e:
        print(f"  [Error] {e}")

if __name__ == "__main__":
    test_ping("127.0.0.1")       # Localhost
    test_ping("192.168.1.254")   # Likely Empty
    test_ping("123.123.123.123") # Public/Random
    test_ping("10.0.0.99")       # Random local
    test_ping("fake_host")      
