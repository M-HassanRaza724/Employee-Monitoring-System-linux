from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models import Agent, Command, Log, Notification, ProcessBlocklist
import schemas
from database import get_db
import os
from datetime import datetime, timedelta, timezone
import json
from enums import LogEventType
from sqlalchemy import desc
from fastapi.responses import FileResponse 
import report_gen


def _as_utc(value):
    if not value:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _is_recent(last_seen, cutoff_time):
    candidate = _as_utc(last_seen)
    return bool(candidate and candidate >= cutoff_time)

# Prefix is /api/admin so it doesn't clash with /api/agent
router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])



@router.get("/agents", response_model=list[schemas.AgentResponse])
def get_all_agents(db: Session = Depends(get_db)):
    """React dashboard calls this to list all monitored laptops."""
    return db.query(Agent).all()

@router.get("/logs/{agent_id}", response_model=list[schemas.LogResponse])
def get_agent_logs(agent_id: str, db: Session = Depends(get_db)):
    """Fetches all logs for a specific agent, sorted by newest first."""
    logs = db.query(Log).filter(Log.agent_id == agent_id).order_by(Log.timestamp.desc()).all()
    return logs

@router.post("/command", response_model=schemas.CommandResponse)
def issue_command(cmd_data: schemas.CommandCreate, db: Session = Depends(get_db)):
    """Admin clicks 'Restrict Access' or 'Kill Process' on the dashboard.
       This saves the command to the DB as 'Pending'."""
    
    # Verify the agent actually exists
    agent = db.query(Agent).filter(Agent.id == cmd_data.agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")

    db_cmd = Command(agent_id=cmd_data.agent_id, command_string=cmd_data.command_string)
    db.add(db_cmd)
    db.commit()
    db.refresh(db_cmd)
    
    return db_cmd

@router.get("/screenshots/{agent_id}")
def get_agent_screenshots(agent_id: str):
    """Returns a list of image URLs for a specific agent's screenshots."""
    directory = "uploads/screenshots"
    
    # If the folder doesn't exist yet, return an empty list
    if not os.path.exists(directory):
        return []

    # Search the folder for any files belonging to this specific agent
    prefix = f"agent_{agent_id}_"
    images = []
    
    for filename in os.listdir(directory):
        if filename.startswith(prefix):
            # Construct the URL that the React frontend will use
            image_url = f"http://localhost:8000/uploads/screenshots/{filename}"
            images.append({"filename": filename, "url": image_url})
            
    return images

@router.get("/stats", response_model=schemas.GlobalStatsResponse)
def get_global_stats(db: Session = Depends(get_db)):
    """API 1: Returns top-level metrics for the Admin Homepage."""
    
    # Calculate the cutoff time for "Online" (e.g., 25 seconds ago)
    # If they haven't pinged in 25 seconds, consider them offline.
    cutoff_time = datetime.now(timezone.utc) - timedelta(seconds=25)
    
    # 1. Total Agents
    total_agents = db.query(Agent).count()
    
    # 2. Online Agents (last_seen is newer than the cutoff time)
    online_count = sum(1 for agent in db.query(Agent).all() if _is_recent(agent.last_seen, cutoff_time))
    
    # 3. Offline Agents
    offline_count = total_agents - online_count
    
    # 4. Total Flagged Processes across ALL agents
    # Compute dynamically from the latest PROCESS_SNAPSHOT of all online agents
    blocklist = [b.process_name.lower() for b in db.query(ProcessBlocklist).all()]
    flagged_count = 0
    for agent in db.query(Agent).all():
        if _is_recent(agent.last_seen, cutoff_time):
            latest_snapshot = db.query(Log).filter(
                Log.agent_id == agent.id,
                Log.event_type == LogEventType.PROCESS_SNAPSHOT
            ).order_by(desc(Log.timestamp)).first()
            if latest_snapshot:
                try:
                    data = json.loads(latest_snapshot.event_data)
                    processes = data if isinstance(data, list) else data.get("processes", [])
                    for p in processes:
                        pname = p.get("process_name", p.get("name", "")).lower()
                        if pname in blocklist:
                            flagged_count += 1
                except json.JSONDecodeError:
                    pass

    return {
        "total_employees": total_agents,
        "online_count": online_count,
        "offline_count": offline_count,
        "total_flagged_processes": flagged_count
    }


@router.get("/stats/{agent_id}", response_model=schemas.EmployeeStatResponse)
def get_employee_stats(agent_id: str, db: Session = Depends(get_db)):
    """API 2: Returns specific metrics for a single employee's detail page."""
    
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Check if this specific user is online right now
    cutoff_time = datetime.now(timezone.utc) - timedelta(seconds=25)
    
    # Safety check in case last_seen is null on brand new agents
    is_online = _is_recent(agent.last_seen, cutoff_time)

    # Count how many flagged processes belong specifically to THIS agent AT THIS INSTANT
    blocklist = {b.process_name.lower() for b in db.query(ProcessBlocklist).all()}
    flagged_count = 0
    
    if is_online:
        latest_snapshot = db.query(Log).filter(
            Log.agent_id == agent_id,
            Log.event_type == LogEventType.PROCESS_SNAPSHOT
        ).order_by(desc(Log.timestamp)).first()
        
        if latest_snapshot:
            try:
                data = json.loads(latest_snapshot.event_data)
                processes = data if isinstance(data, list) else data.get("processes", [])
                for proc in processes:
                    pname = proc.get("process_name", proc.get("name", "")).lower()
                    if pname in blocklist:
                        flagged_count += 1
            except json.JSONDecodeError:
                pass
    return {
        "agent_id": agent.id,
        "hostname": agent.hostname,
        "ip_address": agent.ip_address,
        "flagged_processes_count": flagged_count,
        "is_online": is_online
    }
    
@router.get("/processes/flagged")
def get_flagged_processes(db: Session = Depends(get_db)):
    # Dynamically extract current flagged processes from latest PROCESS_SNAPSHOT of all online agents
    cutoff_time = datetime.now(timezone.utc) - timedelta(seconds=25)
    blocklist = {b.process_name.lower() for b in db.query(ProcessBlocklist).all()}
    
    current_flagged = []
    
    for agent in db.query(Agent).all():
        if _is_recent(agent.last_seen, cutoff_time):
            latest_snapshot = db.query(Log).filter(
                Log.agent_id == agent.id,
                Log.event_type == LogEventType.PROCESS_SNAPSHOT
            ).order_by(desc(Log.timestamp)).first()
            
            if latest_snapshot:
                try:
                    data = json.loads(latest_snapshot.event_data)
                    processes = data if isinstance(data, list) else data.get("processes", [])
                    for proc in processes:
                        pname = proc.get("process_name", proc.get("name", "")).lower()
                        if pname in blocklist:
                            # Map exactly what the frontend expects
                            current_flagged.append({
                                "id": f"{agent.id}_{proc.get('pid')}",
                                "agent_id": agent.id,
                                "agent_hostname": agent.hostname,
                                "pid": proc.get("pid"),
                                "process_name": pname,
                                "memory_usage": proc.get("memory", "Unknown"),
                                "timestamp": latest_snapshot.timestamp
                            })
                except json.JSONDecodeError:
                    pass
                    
    # The frontend expects an array of these objects
    return current_flagged


@router.get("/processes/{agent_id}")
def get_latest_processes(agent_id: str, db: Session = Depends(get_db)):
    latest_snapshot = db.query(Log).filter(
        Log.agent_id == agent_id,
        Log.event_type == LogEventType.PROCESS_SNAPSHOT
    ).order_by(desc(Log.timestamp)).first()
    
    if not latest_snapshot:
        return {"processes": []}
        
    try:
        # Assuming the endpoint uploaded the processes as a JSON string
        return {"processes": json.loads(latest_snapshot.event_data)}
    except json.JSONDecodeError:
        return {"processes": [], "error": "Could not parse process data"}

@router.post("/processes/{pid}/kill")
def kill_process(pid: int, payload: schemas.KillProcessRequest, db: Session = Depends(get_db)):
    # Queue a native kill command for the agent
    kill_cmd = Command(
        agent_id=payload.agent_id,
        command_string=f"kill {pid}",
        status="Pending"
    )
    db.add(kill_cmd)
    db.commit()
    db.refresh(kill_cmd)
    
    return {"status": "success", "message": f"Kill command for PID {pid} queued."}



@router.post("/screenshot/{agent_id}")
def request_screenshot(agent_id: str, db: Session = Depends(get_db)):
    # The endpoint network_client.py should be programmed to recognize 
    # the word "screenshot" as a trigger to capture and upload an image
    screenshot_cmd = Command(
        agent_id=agent_id,
        command_string="screenshot",
        status="Pending"
    )
    db.add(screenshot_cmd)
    db.commit()
    
    return {"status": "success", "message": "Screenshot command queued. Waiting for agent beacon."}

@router.get("/screenshot/{agent_id}/latest")
def get_latest_screenshot(agent_id: str):
    import os
    import glob
    
    # Path where screenshots are saved (as defined in agent.py)
    screenshot_dir = "uploads/screenshots"
    if not os.path.exists(screenshot_dir):
        raise HTTPException(status_code=404, detail="No screenshots directory found.")
        
    # Search for all screenshots belonging to this agent (including .jpeg and .jpg)
    pattern = os.path.join(screenshot_dir, f"agent_{agent_id}_*")
    files = [f for f in glob.glob(pattern) if f.endswith(".jpg") or f.endswith(".jpeg")]
    
    if not files:
        raise HTTPException(status_code=404, detail="No screenshots found for this agent.")
        
    # Sort files by modification time (newest first)
    files.sort(key=os.path.getmtime, reverse=True)
    latest_file = files[0]
    
    # The frontend expects a URL path that the backend serves
    # e.g., if the backend mounts 'uploads' as '/uploads', return that
    return {"status": "success", "url": f"/{latest_file}"}



@router.get("/report/{agent_id}") # Note: Changed from POST to GET so the browser can easily download it
def download_agent_report(agent_id: str, db: Session = Depends(get_db)):
    """Generates a PDF report and streams it directly to the frontend for download."""
    try:
        # 1. Generate the PDF and get the file path
        pdf_path = report_gen.generate_agent_report(agent_id, db)
        
        # 2. Return the file as a downloadable attachment
        return FileResponse(
            path=pdf_path, 
            media_type="application/pdf",
            filename=f"Security_Report_{agent_id[:8]}.pdf"
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        print(f"Error generating report: {e}")
        raise HTTPException(status_code=500, detail="Failed to generate PDF report")

@router.get("/blocklist", response_model=list[schemas.ProcessBlocklistResponse])
def get_blocklist(db: Session = Depends(get_db)):
    """Fetch the dynamic process blocklist."""
    return db.query(ProcessBlocklist).order_by(desc(ProcessBlocklist.created_at)).all()

@router.post("/blocklist", response_model=schemas.ProcessBlocklistResponse)
def add_to_blocklist(item: schemas.ProcessBlocklistCreate, db: Session = Depends(get_db)):
    """Add a new process to the dynamic blocklist."""
    # Check if it already exists
    existing = db.query(ProcessBlocklist).filter(ProcessBlocklist.process_name.ilike(item.process_name)).first()
    if existing:
        raise HTTPException(status_code=400, detail="Process already in blocklist")
        
    db_item = ProcessBlocklist(process_name=item.process_name, added_by="Admin Dashboard")
    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    return db_item

@router.delete("/blocklist/{item_id}")
def delete_from_blocklist(item_id: int, db: Session = Depends(get_db)):
    """Remove a process from the dynamic blocklist."""
    item = db.query(ProcessBlocklist).filter(ProcessBlocklist.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Blocklist item not found")
        
    db.delete(item)
    db.commit()
    return {"status": "success", "message": f"Removed {item.process_name} from blocklist"}