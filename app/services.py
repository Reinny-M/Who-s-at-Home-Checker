from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from . import models, scanner

def update_devices_from_scan(db: Session, scan_results: list):
    """
    Updates the database with results from a network scan (IP-First).
    """
    # 1. Mark all currently tracked IPs as "potentially offline" if needed, 
    # but for now we just update hits.
    
    for device_data in scan_results:
        # scan_results is now [{ip, mac, hostname, status}, ...]
        ip = device_data["ip"]
        mac = device_data.get("mac")
        hostname = device_data.get("hostname")

        # Find device by IP (Single Source of Truth)
        db_device = db.query(models.Device).filter(models.Device.ip_address == ip).first()
        
        if db_device:
            # Update existing
            db_device.last_seen = datetime.utcnow()
            if mac: db_device.mac_address = mac
            if hostname: db_device.hostname = hostname
        else:
            # Create new device automatically? 
            # Or just log it? Let's create it as unassigned.
            new_device = models.Device(
                ip_address=ip,
                mac_address=mac,
                hostname=hostname,
                last_seen=datetime.utcnow()
            )
            db.add(new_device)
    
    db.commit()

def update_presence_status(db: Session, grace_period_minutes: int = 5):
    """
    Updates the 'is_home' status.
    Now simpler: If IP was seen recently, you are home.
    """
    cutoff_time = datetime.utcnow() - timedelta(minutes=grace_period_minutes)
    people = db.query(models.Person).all()
    
    for person in people:
        is_home_now = False
        
        # Check all devices assigned to this person
        for device in person.devices:
            # Simple check: Was this IP seen recently?
            # The scanner now runs reliably, so last_seen should be fresh.
            if device.last_seen and device.last_seen > cutoff_time:
                is_home_now = True
                break
        
        # Log status change
        if person.is_home != is_home_now:
            person.is_home = is_home_now
            person.last_seen = datetime.utcnow()
            
            event = "ARRIVED" if is_home_now else "DEPARTED"
            log = models.PresenceLog(
                person_id=person.id, 
                event_type=event, 
                timestamp=datetime.utcnow()
            )
            db.add(log)

    db.commit()

def refresh_device_status(db: Session, ip: str):
    """
    Force checks a single device and updates its status.
    Uses robust logging to help debugging.
    """
    start_time = datetime.utcnow()
    print(f"[MANUAL SCAN] Checking {ip}...")
    
    s = scanner.NetworkScanner()
    result = s.scan_single_host(ip)
    
    device = db.query(models.Device).filter(models.Device.ip_address == ip).first()
    
    status_msg = "OFFLINE"
    if result:
        status_msg = "ONLINE"
    
    print(f"[MANUAL SCAN] Result for {ip}: {status_msg}")

    # Log to DB
    duration = (datetime.utcnow() - start_time).total_seconds() * 1000
    scan_log = models.ScanLog(
        status="MANUAL_REFRESH",
        devices_found=1 if result else 0,
        duration_ms=int(duration),
        message=f"Manual Check: {ip} is {status_msg}"
    )
    db.add(scan_log)

    if device:
        if result:
            # It's online - update last_seen and metadata
            device.last_seen = datetime.utcnow()
            if result.get('mac'): device.mac_address = result['mac']
            if result.get('hostname'): device.hostname = result['hostname']
            print(f"[MANUAL SCAN] Updated {ip} to ONLINE")
        else:
            # It's offline - don't update last_seen (preserve actual last online time)
            # But we still commit the scan log above
            print(f"[MANUAL SCAN] {ip} confirmed OFFLINE, last_seen preserved")
            
        db.commit()
        # Update person status immediately
        update_presence_status(db)
        return True
    
    db.commit() # Save log even if device not found
    return False

# Removed verify_device_online (ping check) because the Scanner is now authoritative.
# We don't need ad-hoc pings if we trust the scan.

def run_scan_and_update(db: Session, ip_range: str = "192.168.1.0/24"):
    start_time = datetime.utcnow()
    s = scanner.NetworkScanner()
    
    try:
        # Use the new scan_subnet method
        results = s.scan_subnet(ip_range)
        update_devices_from_scan(db, results)
        update_presence_status(db)
        
        # Log success
        duration = (datetime.utcnow() - start_time).total_seconds() * 1000
        scan_log = models.ScanLog(
            status="SUCCESS",
            devices_found=len(results),
            duration_ms=int(duration),
            message=f"Scanned {ip_range}"
        )
        db.add(scan_log)
        db.commit()
        return results
        
    except Exception as e:
        # Log failure
        db.rollback()
        scan_log = models.ScanLog(
            status="ERROR",
            devices_found=0,
            message=str(e)
        )
        db.add(scan_log)
        db.commit()
        print(f"Scan Error Logged: {e}")
        return []

def scan_assigned_devices(db: Session):
    """
    Targeted polling: only scan devices assigned to people.
    Uses the same reliable scan_single_host method as manual refresh.
    """
    start_time = datetime.utcnow()
    
    # Get all devices with owners (person_id IS NOT NULL)
    assigned_devices = db.query(models.Device).filter(models.Device.person_id.isnot(None)).all()
    
    if not assigned_devices:
        print("[TARGETED SCAN] No assigned devices to scan")
        return
    
    print(f"[TARGETED SCAN] Scanning {len(assigned_devices)} assigned devices...")
    
    s = scanner.NetworkScanner()
    online_count = 0
    
    try:
        for device in assigned_devices:
            result = s.scan_single_host(device.ip_address)
            
            if result:
                # Device is online
                device.last_seen = datetime.utcnow()
                if result.get('mac'): device.mac_address = result['mac']
                if result.get('hostname'): device.hostname = result['hostname']
                online_count += 1
            # If offline, preserve last_seen (don't update)
        
        # Update all people's presence status
        update_presence_status(db)
        
        # Log success
        duration = (datetime.utcnow() - start_time).total_seconds() * 1000
        scan_log = models.ScanLog(
            status="SUCCESS",
            devices_found=online_count,
            duration_ms=int(duration),
            message=f"Targeted scan: {online_count}/{len(assigned_devices)} online"
        )
        db.add(scan_log)
        db.commit()
        print(f"[TARGETED SCAN] Complete: {online_count}/{len(assigned_devices)} online ({int(duration)}ms)")
        
    except Exception as e:
        db.rollback()
        scan_log = models.ScanLog(
            status="ERROR",
            devices_found=0,
            message=f"Targeted scan error: {str(e)}"
        )
        db.add(scan_log)
        db.commit()
        print(f"[TARGETED SCAN] Error: {e}")

def get_setting(db: Session, key: str, default: str = None) -> str:
    """Get a setting value from the database."""
    setting = db.query(models.Settings).filter(models.Settings.key == key).first()
    if setting:
        return setting.value
    return default

def set_setting(db: Session, key: str, value: str):
    """Set a setting value in the database."""
    setting = db.query(models.Settings).filter(models.Settings.key == key).first()
    if setting:
        setting.value = value
    else:
        setting = models.Settings(key=key, value=value)
        db.add(setting)
    db.commit()

def initialize_default_settings(db: Session):
    """Initialize default settings if they don't exist."""
    if not get_setting(db, "poll_interval_seconds"):
        set_setting(db, "poll_interval_seconds", "10")


