from fastapi import FastAPI, Request, Depends, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from datetime import datetime
from . import models, database, services

# Init Database
models.Base.metadata.create_all(bind=database.engine)

app = FastAPI(title="Who Is at Home")

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Setup templates
templates = Jinja2Templates(directory="templates")

# Dependency
def get_db():
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()

import asyncio

@app.on_event("startup")
async def start_background_scanning():
    """
    Initialize default settings and start targeted polling loop.
    """
    db = database.SessionLocal()
    try:
        services.initialize_default_settings(db)
    finally:
        db.close()
    
    asyncio.create_task(periodic_scan())

async def periodic_scan():
    """Targeted polling loop with configurable interval."""
    while True:
        try:
            db = database.SessionLocal()
            try:
                # Use targeted scanning instead of full subnet scan
                await asyncio.to_thread(services.scan_assigned_devices, db)
                
                # Load interval from settings
                interval = int(services.get_setting(db, "poll_interval_seconds", "10"))
            finally:
                db.close()
        except Exception as e:
            print(f"Background Scan Error: {e}")
            interval = 10  # Fallback to 10 seconds on error
        
        # Wait configured interval before next scan
        await asyncio.sleep(interval)

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request, db: Session = Depends(get_db)):
    people = db.query(models.Person).all()
    # Also get unassigned devices for admin view (to be added)
    unknown_devices = db.query(models.Device).filter(models.Device.person_id == None).all()
    
    # Pass current time for template logic
    request.state.now = datetime.utcnow()
    
    return templates.TemplateResponse("index.html", {
        "request": request, 
        "title": "Dashboard",
        "people": people,
        "unknown_count": len(unknown_devices),
        "unknown_devices": unknown_devices
    })

@app.post("/scan")
async def trigger_scan(background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    # Run scan in background to not block UI
    # Note: Requires sudo now!
    background_tasks.add_task(services.run_scan_and_update, db, "192.168.1.0/24") 
    return RedirectResponse(url="/", status_code=303)

# Admin Routines (Temporary for setup)
@app.post("/setup/demo")
def setup_demo_data(db: Session = Depends(get_db)):
    if not db.query(models.Person).first():
        p1 = models.Person(name="Salman", is_home=False)
        p2 = models.Person(name="Guest", is_home=False)
        db.add(p1)
        db.add(p2)
        db.commit()
    return RedirectResponse(url="/", status_code=303)

@app.post("/people")
async def create_person(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    name = form.get("name")
    if name:
        new_person = models.Person(name=name)
        db.add(new_person)
        db.commit()
    return RedirectResponse(url="/", status_code=303)

@app.post("/devices/assign")
async def assign_device(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    # Now searching by IP (or ID)
    ip = form.get("ip_address")
    person_id = form.get("person_id")
    label = form.get("label")
    
    # Use IP as lookup
    device = db.query(models.Device).filter(models.Device.ip_address == ip).first()
    if device and person_id:
        device.person_id = int(person_id)
        if label: device.label = label
        db.commit()
        services.update_presence_status(db)
        
    return RedirectResponse(url="/", status_code=303)

@app.post("/devices/manual")
async def manual_add_device(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    ip = form.get("ip_address")
    mac = form.get("mac_address")
    label = form.get("label")
    person_id = form.get("person_id")
    
    if ip:
        existing = db.query(models.Device).filter(models.Device.ip_address == ip).first()
        if existing:
            existing.label = label
            if person_id: existing.person_id = int(person_id)
            if mac: existing.mac_address = mac
        else:
            new_device = models.Device(
                ip_address=ip,
                mac_address=mac,
                label=label,
                person_id=int(person_id) if person_id else None,
                last_seen=None # Offline until scanned
            )
            db.add(new_device)
        
        db.commit()
        # Scan immediately?
        # services.run_scan_and_update(db) # Might be too slow for foreground
        
    return RedirectResponse(url="/", status_code=303)

@app.get("/people/{person_id}", response_class=HTMLResponse)
async def read_person(request: Request, person_id: int, db: Session = Depends(get_db)):
    person = db.query(models.Person).filter(models.Person.id == person_id).first()
    if not person:
        return RedirectResponse(url="/")
        
    logs = db.query(models.PresenceLog).filter(models.PresenceLog.person_id == person_id).order_by(models.PresenceLog.timestamp.desc()).limit(50).all()
    
    return templates.TemplateResponse("person_detail.html", {
        "request": request,
        "title": person.name,
        "person": person,
        "logs": logs
    })

@app.post("/devices/refresh")
async def refresh_device(request: Request, db: Session = Depends(get_db)):
    """
    Manual device refresh - returns JSON for AJAX handling.
    """
    form = await request.form()
    
    ip = form.get("ip_address")
    original_ip = form.get("original_ip")
    
    target_ip = original_ip if original_ip else ip
    
    if not target_ip:
        return {"success": False, "message": "No IP provided"}
    
    print(f"[API] Triggering refresh for {target_ip}")
    
    # Perform the scan
    start_time = datetime.utcnow()
    s = services.scanner.NetworkScanner()
    result = s.scan_single_host(target_ip)
    duration = (datetime.utcnow() - start_time).total_seconds()
    
    # Update database
    device = db.query(models.Device).filter(models.Device.ip_address == target_ip).first()
    
    if device and result:
        device.last_seen = datetime.utcnow()
        if result.get('mac'): device.mac_address = result['mac']
        if result.get('hostname'): device.hostname = result['hostname']
        db.commit()
        services.update_presence_status(db)
    
    # Log to database
    scan_log = models.ScanLog(
        status="MANUAL_REFRESH",
        devices_found=1 if result else 0,
        duration_ms=int(duration * 1000),
        message=f"Manual Check: {target_ip} is {'ONLINE' if result else 'OFFLINE'}"
    )
    db.add(scan_log)
    db.commit()
    
    # Return JSON response
    return {
        "success": True,
        "ip": target_ip,
        "status": "online" if result else "offline",
        "duration_ms": int(duration * 1000),
        "details": {
            "mac": result.get('mac') if result else None,
            "hostname": result.get('hostname') if result else None
        }
    }

@app.post("/devices/delete")
async def delete_device(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    ip = form.get("ip_address") # Using IP to delete
    person_id = form.get("person_id")
    
    device = db.query(models.Device).filter(models.Device.ip_address == ip).first()
    if device:
        db.delete(device)
        db.commit()
        services.update_presence_status(db)
        
    url = f"/people/{person_id}" if person_id else "/"
    return RedirectResponse(url=url, status_code=303)

@app.post("/devices/update")
async def update_device(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    original_ip = form.get("original_ip") # Need to know what we are updating
    new_ip = form.get("ip_address")
    label = form.get("label")
    mac = form.get("mac_address")
    person_id = form.get("person_id")

    device = db.query(models.Device).filter(models.Device.ip_address == original_ip).first()
    if device:
        device.label = label
        device.ip_address = new_ip
        if mac: device.mac_address = mac
        db.commit()
        
    url = f"/people/{person_id}" if person_id else "/"
    return RedirectResponse(url=url, status_code=303)

@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, db: Session = Depends(get_db)):
    """Settings page for configuring system behavior."""
    poll_interval = services.get_setting(db, "poll_interval_seconds", "10")
    
    return templates.TemplateResponse("settings.html", {
        "request": request,
        "title": "Settings",
        "poll_interval": poll_interval
    })

@app.post("/settings")
async def update_settings(request: Request, db: Session = Depends(get_db)):
    """Update system settings."""
    form = await request.form()
    poll_interval = form.get("poll_interval_seconds")
    
    # Validate interval (5-300 seconds)
    try:
        interval_int = int(poll_interval)
        if 5 <= interval_int <= 300:
            services.set_setting(db, "poll_interval_seconds", str(interval_int))
        else:
            # Out of range, reset to default
            services.set_setting(db, "poll_interval_seconds", "10")
    except (ValueError, TypeError):
        # Invalid input, reset to default
        services.set_setting(db, "poll_interval_seconds", "10")
    
    return RedirectResponse(url="/settings", status_code=303)


@app.get("/logs", response_class=HTMLResponse)
async def read_logs(request: Request, db: Session = Depends(get_db), page: int = 1):
    """Display scan logs with pagination."""
    # Pagination settings
    per_page = 50
    offset = (page - 1) * per_page
    
    # Get total count
    total_logs = db.query(models.ScanLog).count()
    total_pages = (total_logs + per_page - 1) // per_page  # Ceiling division
    
    # Get logs for current page
    logs = db.query(models.ScanLog).order_by(
        models.ScanLog.timestamp.desc()
    ).limit(per_page).offset(offset).all()
    
    # Auto-cleanup: keep only last 1000 logs
    if total_logs > 1000:
        # Get the timestamp of the 1000th most recent log
        cutoff_log = db.query(models.ScanLog).order_by(
            models.ScanLog.timestamp.desc()
        ).offset(999).limit(1).first()
        
        if cutoff_log:
            # Delete all logs older than the cutoff
            deleted = db.query(models.ScanLog).filter(
                models.ScanLog.timestamp < cutoff_log.timestamp
            ).delete()
            db.commit()
            print(f"[CLEANUP] Removed {deleted} old log entries (keeping last 1000)")
    
    return templates.TemplateResponse("logs.html", {
        "request": request,
        "title": "System Logs",
        "logs": logs,
        "page": page,
        "total_pages": total_pages,
        "total_logs": total_logs
    })
