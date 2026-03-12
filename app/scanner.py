import logging
import socket
from typing import List, Dict
from scapy.all import ARP, Ether, srp, conf

logger = logging.getLogger(__name__)

# Suppress Scapy verbosity
conf.verb = 0

class NetworkScanner:
    def __init__(self, interface: str = None):
        self.interface = interface

    def scan_subnet(self, ip_range: str = "192.168.1.0/24") -> List[Dict[str, str]]:
        """
        Performs a full ARP sweep of the subnet using Scapy.
        Returns a list of all discovered devices.
        """
        logger.info(f"Starting Scapy ARP Sweep on {ip_range}...")
        
        try:
            # Construct ARP Request (Who has IP?)
            # ff:ff:ff:ff:ff:ff = Broadcast MAC
            arp = ARP(pdst=ip_range)
            ether = Ether(dst="ff:ff:ff:ff:ff:ff")
            packet = ether/arp

            # Send and receive (Layer 2)
            # timeout=3s (increased), retry=2 (aggressive probing)
            result = srp(packet, timeout=3, retry=2, verbose=0, iface=self.interface)[0]
            
            discovered_devices = []
            
            for sent, received in result:
                # received is an ARP reply packet
                device = {
                    "ip": received.psrc,
                    "mac": received.hwsrc,
                    "hostname": self._get_hostname(received.psrc),
                    "status": "online"
                }
                discovered_devices.append(device)
            
            logger.info(f"Scan complete. Found {len(discovered_devices)} active hosts.")
            return discovered_devices

        except PermissionError:
            logger.critical("Scapy requires ROOT privileges. Please run with sudo.")
            return []
        except Exception as e:
            logger.error(f"Scapy Scan Error: {e}")
            import traceback
            traceback.print_exc()
            return []

    def scan_single_host(self, ip: str) -> Dict[str, str]:
        """
        Scans a single IP (ARP + ICMP) to check status.
        Returns device dict if found, else None.
        """
        logger.info(f"Scanning single host: {ip}")
        try:
            # 1. Try ARP first (Layer 2 - strict local)
            arp = ARP(pdst=ip)
            ether = Ether(dst="ff:ff:ff:ff:ff:ff")
            packet = ether/arp
            # Robust settings: timeout=3s, retry=2 (Same as background scan)
            result = srp(packet, timeout=3, retry=2, verbose=0, iface=self.interface)[0]
            
            if result:
                received = result[0][1]
                return {
                    "ip": received.psrc,
                    "mac": received.hwsrc,
                    "hostname": self._get_hostname(received.psrc),
                    "status": "online"
                }
            
            # 2. If ARP fails (maybe routed?), try ICMP Ping
            # (We restored strict OS ping earlier, so let's stick to that for reliability)
            if self.ping_check(ip): 
                 return {
                    "ip": ip,
                    "mac": None, # Can't get MAC across router easily
                    "hostname": self._get_hostname(ip),
                    "status": "online"
                }

            return None
            
        except Exception as e:
            logger.error(f"Single Host Scan Error: {e}")
            return None

    def _get_hostname(self, ip: str) -> str:
        try:
            return socket.gethostbyaddr(ip)[0]
        except (socket.herror, socket.timeout):
            return None

    def ping_check(self, ip: str) -> bool:
        """
        Uses OS ping command to check if a device is online.
        """
        import subprocess
        import platform
        
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        timeout_flag = '-w' if platform.system().lower() == 'linux' else '-W'
        
        # Mac ping -W is in milliseconds, Linux -w is in seconds
        timeout_val = '1000' if platform.system().lower() == 'darwin' else '1'
        
        command = ['ping', param, '1', timeout_flag, timeout_val, ip]
        
        try:
            # Check call returns 0 for success, raises CalledProcessError for non-zero
            subprocess.check_call(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            logger.info(f"Ping {ip} SUCCESS (OS Command)")
            return True
        except subprocess.CalledProcessError:
            return False
        except Exception as e:
            logger.error(f"Ping failed for {ip}: {e}")
            return False


