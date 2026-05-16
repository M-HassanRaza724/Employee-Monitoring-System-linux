from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
import models, schemas
from database import get_db
import shutil 
import os

# This sets up the prefix so all routes here start with /api/agent
router = APIRouter(prefix="/api/agent", tags=["Agent Operations"])

@router.post("/register", response_model=schemas.AgentResponse)
def register_agent(agent_data: schemas.AgentRegister, db: Session = Depends(get_db)):
    """Registers a new agent OR returns the ID of an existing one."""
    
    # 1. Check if this machine has already registered in the past
    existing_agent = db.query(models.Agent).filter(models.Agent.mac_addr == agent_data.mac_addr).first()
    
    if existing_agent:
        if existing_agent.hostname != agent_data.hostname:
            
            alert_msg = (
                f"EVASION ALERT: Agent #{existing_agent.id} changed their "
                f"hostname from '{existing_agent.hostname}' to '{agent_data.hostname}'."
            )
            
            new_alert = models.Notification(message=alert_msg, type="Warning")
            db.add(new_alert)
            
            existing_agent.hostname = agent_data.hostname

        # Machine rebooted. Update its IP in case it changed, and return the old ID
        existing_agent.ip_address = agent_data.ip_address
        db.commit()
        db.refresh(existing_agent)
        return existing_agent
        
    # 2. Never seen this HWID before. Create a brand new agent.
    db_agent = models.Agent(**agent_data.model_dump())
    db.add(db_agent)
    db.commit()
    db.refresh(db_agent)
    return db_agent

@router.post("/beacon/{agent_id}", response_model=list[schemas.CommandResponse])
def agent_beacon(agent_id: int, db: Session = Depends(get_db)):
    """The heartbeat. Agent calls this every X seconds to show it's online and fetch commands."""
    agent = db.query(models.Agent).filter(models.Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found. Register first.")
    
    # 2. Update the 'last_seen' timestamp to right now
    agent.last_seen = func.now()
    
    # 3. Fetch any commands waiting for this agent
    commands = db.query(models.Command).filter(
        models.Command.agent_id == agent_id, 
        models.Command.status == "Pending"
    ).all()

    # 4. Mark them as sent so we don't send them again next beacon
    for cmd in commands:
        cmd.status = "Sent"

    db.commit()
    return commands

@router.post("/upload/logs/{agent_id}")
def upload_logs(agent_id: int, log_data: schemas.LogCreate, db: Session = Depends(get_db)):
    """Agent dumps keystrokes, process lists, or USB events here."""
    db_log = models.Log(agent_id=agent_id, **log_data.model_dump())
    db.add(db_log)
    db.commit()
    return {"status": "success", "message": "Logs secured."}


@router.post("/upload/screenshot/{agent_id}")
def upload_screenshot(agent_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Agent uploads a compressed screenshot JPEG here."""
    
    # 1. Verify the agent actually exists in the database
    agent = db.query(models.Agent).filter(models.Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
        
    # 2. Ensure the storage directory exists safely
    os.makedirs("uploads/screenshots", exist_ok=True)
    
    # 3. Create a unique filename (e.g., agent_1_screenshot_16345.jpg)
    file_path = f"uploads/screenshots/agent_{agent_id}_{file.filename}"
    
    # 4. Stream the file to the disk
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    return {"status": "success", "message": "Screenshot secured.", "saved_path": file_path}