from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models import Agent, Command, Log, Notification
import schemas
from database import get_db
import os
from datetime import datetime, timedelta, timezone

# Prefix is /api/admin so it doesn't clash with /api/agent
router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])

@router.get("/agents", response_model=list[schemas.AgentResponse])
def get_all_agents(db: Session = Depends(get_db)):
    """React dashboard calls this to list all monitored laptops."""
    return db.query(Agent).all()

@router.get("/logs/{agent_id}", response_model=list[schemas.LogResponse])
def get_agent_logs(agent_id: int, db: Session = Depends(get_db)):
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
def get_agent_screenshots(agent_id: int):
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
    
    # Calculate the cutoff time for "Online" (e.g., 2 minutes ago)
    # If they haven't pinged in 3 minutes, consider them offline.
    cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=2)
    
    # 1. Total Agents
    total_agents = db.query(Agent).count()
    
    # 2. Online Agents (last_seen is newer than the cutoff time)
    online_count = db.query(Agent).filter(Agent.last_seen >= cutoff_time).count()
    
    # 3. Offline Agents
    offline_count = total_agents - online_count
    
    # 4. Total Flagged Processes across ALL agents
    flagged_count = db.query(Log).filter(Log.event_type == "Flagged_Process").count()
    
    return {
        "total_employees": total_agents,
        "online_count": online_count,
        "offline_count": offline_count,
        "total_flagged_processes": flagged_count
    }


@router.get("/stats/{agent_id}", response_model=schemas.EmployeeStatResponse)
def get_employee_stats(agent_id: int, db: Session = Depends(get_db)):
    """API 2: Returns specific metrics for a single employee's detail page."""
    
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Check if this specific user is online right now
    cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=3)
    
    # Safety check in case last_seen is null on brand new agents
    if agent.last_seen and agent.last_seen.replace(tzinfo=timezone.utc) >= cutoff_time:
        is_online = True
    else:
        is_online = False

    # Count how many flagged processes belong specifically to THIS agent
    flagged_count = db.query(Log).filter(
        Log.agent_id == agent_id,
        Log.event_type == "Flagged_Process"
    ).count()
    
    return {
        "agent_id": agent.id,
        "hostname": agent.hostname,
        "ip_address": agent.ip_address,
        "flagged_processes_count": flagged_count,
        "is_online": is_online
    }