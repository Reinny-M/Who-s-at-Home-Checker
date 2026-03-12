import logging
import sys
from scapy.all import ARP, Ether, srp
import netifaces

# Configure logging to show everything
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

def test_scan(ip_range="192.168.1.0/24"):
    print(f"[*] Starting test scan on {ip_range}...")
    
    try:
        # Check default interface
        gws = netifaces.gateways()
        default_gw = gws.get('default', {}).get(netifaces.AF_INET)
        if default_gw:
            iface = default_gw[1]
            print(f"[*] Default gateway interface: {iface}")
        else:
            print("[!] Could not determine default interface")
            iface = None

        arp = ARP(pdst=ip_range)
        ether = Ether(dst="ff:ff:ff:ff:ff:ff")
        packet = ether/arp

        print("[*] Sending ARP packets configured as:")
        print(f"    Interface: {iface}")
        print(f"    Target: {ip_range}")

        # Send packet
        result = srp(packet, timeout=2, verbose=1, iface=iface)[0]
        
        print(f"[*] Scan complete. Found {len(result)} devices.")
        for sent, received in result:
            print(f"    - IP: {received.psrc}\tMAC: {received.hwsrc}")
            
    except PermissionError:
        print("\n[CRITICAL] Permission Error: You need to run this script with 'sudo'.")
        print("Scapy requires root privileges to send packets on macOS.")
    except Exception as e:
        print(f"\n[ERROR] An error occurred: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_scan()
